"""Deterministic SimPy boundary and bus/passenger simulation engine."""

from __future__ import annotations

import copy
import heapq
import itertools
import logging
import math
from collections.abc import Callable, Generator
from typing import Any

import simpy

from models import (
    PendingConfigurationError,
    bpr_travel_time,
    cumulative_stop_distances,
    dwell_time,
    get_next_stop,
    signal_delay,
    validate_runtime_config,
)

from .bus import Bus
from .bus_stop import BusStop
from .passenger import Passenger
from .passenger_generator import PassengerGenerator

logger = logging.getLogger(__name__)

EVENT_PRIORITY: dict[str, int] = {
    "passenger_arrival": 0,
    "bus_arrival": 1,
    "passenger_alighting": 2,
    "passenger_boarding": 3,
    "dwell_end": 4,
    "terminal_arrival": 5,
    "terminal_dwell_complete": 5,
    "layover_start": 5,
    "layover_end": 5,
    "direction_reversal": 5,
    "terminal_boarding": 5,
    "terminal_boarding_complete": 6,
    "bus_departure": 6,
    "simulation_cutoff": 7,
    "snapshot_sampling": 8,
}

EventHandler = Callable[[float, int, int, str, dict[str, Any]], None]


class PriorityEventScheduler:
    """Dispatches all simulation events through one ordered heap and SimPy process."""

    def __init__(self, env: simpy.Environment, horizon_min: float = 180.0) -> None:
        """Creates a scheduler bound to a SimPy environment."""
        if not isinstance(env, simpy.Environment):
            raise TypeError("env must be a simpy.Environment.")
        if isinstance(horizon_min, bool) or not isinstance(horizon_min, (int, float)):
            raise TypeError("horizon_min must be a real number.")
        if not math.isfinite(horizon_min) or horizon_min <= 0:
            raise ValueError("horizon_min must be finite and greater than zero.")
        self.env = env
        self.horizon_min = float(horizon_min)
        self._heap: list[tuple[float, int, int, str, EventHandler, dict[str, Any]]] = []
        self._seq_counter = itertools.count(0)
        self.cutoff_reached = False
        self._active_callback: tuple[float, int, str] | None = None

    def schedule(
        self,
        at_time: float,
        event_type: str,
        handler: EventHandler,
        payload: dict[str, Any],
    ) -> bool:
        """Adds an event if it falls within the current time and horizon bounds."""
        if isinstance(at_time, bool) or not isinstance(at_time, (int, float)):
            raise TypeError("at_time must be a real number.")
        if not math.isfinite(at_time):
            raise ValueError("at_time must be finite.")
        if event_type not in EVENT_PRIORITY:
            raise ValueError(f"Unknown event_type {event_type!r}.")
        if not callable(handler):
            raise TypeError("handler must be callable.")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict.")
        event_time = round(float(at_time), 9)
        if event_time < round(float(self.env.now), 9) or event_time > self.horizon_min:
            return False
        if self.cutoff_reached and event_type != "snapshot_sampling":
            return False
        active = self._active_callback
        if active is not None:
            active_time, active_priority, active_type = active
            if event_time == active_time and EVENT_PRIORITY[event_type] < active_priority:
                raise RuntimeError(
                    "Cannot schedule a same-time lower-priority event while "
                    f"{active_type!r} (priority {active_priority}) is running: "
                    f"{event_type!r} has priority {EVENT_PRIORITY[event_type]}."
                )
        heapq.heappush(
            self._heap,
            (
                event_time,
                EVENT_PRIORITY[event_type],
                next(self._seq_counter),
                event_type,
                handler,
                payload,
            ),
        )
        return True

    def run_process(self) -> Generator[simpy.events.Event, None, None]:
        """SimPy process that dispatches queued events in global priority order."""
        while self._heap:
            time_min, priority, sequence_id, event_type, handler, payload = heapq.heappop(
                self._heap
            )
            if time_min > float(self.env.now):
                yield self.env.timeout(time_min - float(self.env.now))
            if event_type == "simulation_cutoff":
                self.cutoff_reached = True
            self._active_callback = (time_min, priority, event_type)
            try:
                handler(time_min, priority, sequence_id, event_type, payload)
            finally:
                self._active_callback = None


class _Simulation:
    """Owns run-local entities and event handlers for one simulation."""

    def __init__(
        self,
        config: dict[str, Any],
        route_data: dict[str, Any],
        scenario_id: str,
        run_id: str,
        random_seed: int,
        generated_passengers: list[Passenger],
    ) -> None:
        self.config = config
        self.route_data = route_data
        self.phase_controlled_signals = route_data.get("signal_control") == "phase"
        self.scenario_id = scenario_id
        self.run_id = run_id
        self.random_seed = random_seed
        self.duration_min = float(config["simulation"]["duration_min"])
        self.sampling_interval_min = float(config["simulation"]["sampling_interval_min"])
        raw_stops = route_data["stops"]
        self.stop_ids = [stop["stop_id"] for stop in raw_stops]
        segment_distances = [float(segment["distance_km"]) for segment in route_data["segments"]]
        self.stop_distances = cumulative_stop_distances(segment_distances)
        self.stop_ids_by_index = list(self.stop_ids)
        self.stops = [
            BusStop(stop_id, index, self.stop_distances[index])
            for index, stop_id in enumerate(self.stop_ids)
        ]
        self.env = simpy.Environment()
        self.scheduler = PriorityEventScheduler(self.env, self.duration_min)
        self.passengers: dict[str, Passenger] = {
            passenger.passenger_id: passenger for passenger in generated_passengers
        }
        self.buses: dict[str, Bus] = {}
        self.events: list[dict[str, Any]] = []
        self.positions: list[dict[str, Any]] = []
        self.queues: list[dict[str, Any]] = []
        self.segment_traversals: list[dict[str, Any]] = []
        self.captured_timestamps: set[float] = set()
        self.scheduled_snapshot_timestamps: set[float] = set()
        self.stop_activity: dict[str, dict[str, int]] = {}
        self.signal_lookup: dict[tuple[int, str | None], list[dict[str, Any]]] = {}
        self._index_signals()
        self._create_buses()
        for passenger in generated_passengers:
            self.scheduler.schedule(
                passenger.arrival_time_min,
                "passenger_arrival",
                self._dispatch,
                {"passenger_id": passenger.passenger_id},
            )

    def _index_signals(self) -> None:
        signals = self.route_data["signals"]
        values = list(signals.values()) if isinstance(signals, dict) else signals
        for signal in values:
            if not isinstance(signal, dict):
                raise TypeError("Every route_data signal entry must be a dict.")
            segment_index = signal.get("segment_index")
            if isinstance(segment_index, bool) or not isinstance(segment_index, int):
                raise TypeError("Each signal requires an integer segment_index.")
            if not 0 <= segment_index < len(self.route_data["segments"]):
                raise ValueError(f"Signal segment_index {segment_index} is out of range.")
            direction = signal.get("direction")
            if direction not in (None, "outbound", "inbound"):
                raise ValueError(f"Invalid signal direction: {direction!r}.")
            self.signal_lookup.setdefault((segment_index, direction), []).append(signal)

    def _create_buses(self) -> None:
        fleet = self.config["fleet"]
        fleet_size = fleet["fleet_size"]
        initial_positions = fleet["initial_positions"]
        departure_schedule = fleet["departure_schedule_min"]
        if not isinstance(initial_positions, list) or len(initial_positions) != fleet_size:
            raise ValueError("fleet.initial_positions must contain one entry per bus.")
        if not isinstance(departure_schedule, list) or len(departure_schedule) != fleet_size:
            raise ValueError("fleet.departure_schedule_min must contain one entry per bus.")
        if len(self.stop_ids) != 20:
            raise ValueError("route_data must contain exactly 20 ordered stops.")
        for index, (position, departure_time) in enumerate(
            zip(initial_positions, departure_schedule, strict=True)
        ):
            direction: str | None = None
            if isinstance(position, dict):
                stop_index = position.get("stop_index")
                direction = position.get("direction")
            else:
                stop_index = position
            if isinstance(stop_index, bool) or not isinstance(stop_index, int):
                raise TypeError("Each initial bus stop position must be an integer.")
            if not 0 <= stop_index < len(self.stop_ids):
                raise ValueError(f"Initial bus stop index {stop_index} is out of range.")
            if direction is None:
                if stop_index == 0:
                    direction = "outbound"
                elif stop_index == len(self.stop_ids) - 1:
                    direction = "inbound"
                else:
                    raise ValueError(
                        "An initial bus at an intermediate stop requires an explicit direction."
                    )
            if direction not in ("outbound", "inbound"):
                raise ValueError(f"Invalid initial bus direction: {direction!r}.")
            if isinstance(departure_time, bool) or not isinstance(departure_time, (int, float)):
                raise TypeError("Departure schedule times must be real numbers.")
            if not math.isfinite(departure_time) or not 0 <= departure_time <= self.duration_min:
                raise ValueError("Departure schedule times must fall within the simulation horizon.")
            bus_id = f"B{index + 1:02d}"
            self.buses[bus_id] = Bus(
                bus_id=bus_id,
                capacity=fleet["bus_capacity"],
                direction=direction,
                stop_index=stop_index,
                distance_km=self.stop_distances[stop_index],
            )
            self.scheduler.schedule(
                float(departure_time),
                "passenger_boarding",
                self._dispatch,
                {"bus_id": bus_id},
            )

    def _index_signal_delay(self, segment_index: int, direction: str) -> float:
        matches = [
            *self.signal_lookup.get((segment_index, direction), []),
            *self.signal_lookup.get((segment_index, None), []),
        ]
        delay = 0.0
        for signal in matches:
            delay += signal_delay(
                signal["cycle_min"], signal["green_ratio"], signal["saturation_ratio"]
            )
        return delay

    def _phase_signal_wait(
        self, segment_index: int, direction: str, arrival_time_min: float
    ) -> float:
        """Return real red-phase wait using the same clock offsets as the UI."""
        signals = [
            *self.signal_lookup.get((segment_index, direction), []),
            *self.signal_lookup.get((segment_index, None), []),
        ]
        wait = 0.0
        for signal in signals:
            cycle = float(signal["cycle_min"])
            amber = cycle * 0.08
            green = max(0.0, cycle * float(signal["green_ratio"]) - amber)
            offset = 0.0 if direction == "outbound" else cycle / 2
            signal_arrival = arrival_time_min + wait
            phase = (signal_arrival + segment_index * 0.17 + offset) % cycle
            if phase >= green:
                wait += cycle - phase
        return wait

    def _dispatch(
        self,
        time_min: float,
        priority: int,
        sequence_id: int,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        if event_type != "snapshot_sampling":
            self.events.append(self._event_record(time_min, priority, sequence_id, event_type, payload))
        handlers: dict[str, Callable[[float, dict[str, Any]], None]] = {
            "passenger_arrival": self._passenger_arrival,
            "bus_arrival": self._bus_arrival,
            "passenger_alighting": self._passenger_alighting,
            "passenger_boarding": self._passenger_boarding,
            "dwell_end": self._dwell_end,
            "terminal_arrival": self._terminal_arrival,
            "terminal_dwell_complete": self._terminal_dwell_complete,
            "layover_start": self._layover_start,
            "layover_end": self._layover_end,
            "direction_reversal": self._direction_reversal,
            "terminal_boarding": self._terminal_boarding,
            "terminal_boarding_complete": self._terminal_boarding_complete,
            "bus_departure": self._bus_departure,
            "simulation_cutoff": self._simulation_cutoff,
            "snapshot_sampling": self._snapshot_sampling,
        }
        handlers[event_type](time_min, payload)

    def _event_record(
        self, time_min: float, priority: int, sequence_id: int, event_type: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        bus_id = payload.get("bus_id")
        bus = self.buses.get(bus_id) if bus_id else None
        stop_id = payload.get("stop_id")
        if stop_id is None and bus is not None:
            stop_id = self.stop_ids[bus.stop_index]
        record: dict[str, Any] = {
            "event_id": f"E{len(self.events) + 1:06d}",
            "time_min": time_min,
            "priority": priority,
            "sequence_id": sequence_id,
            "event_type": event_type,
            "bus_id": bus_id,
            "stop_id": stop_id,
            "direction": bus.direction if bus is not None else payload.get("direction"),
            "passenger_count": bus.passenger_count if bus is not None else None,
            "capacity": bus.capacity if bus is not None else None,
            "details": {},
        }
        if event_type == "direction_reversal" and bus is not None:
            record["direction"] = "inbound" if bus.direction == "outbound" else "outbound"
        if event_type == "bus_departure" and bus is not None:
            record["passenger_count"] = bus.passenger_count
            record["capacity"] = bus.capacity
        if "passenger_id" in payload:
            record["details"] = {"passenger_id": payload["passenger_id"]}
        return record

    def _passenger_arrival(self, time_min: float, payload: dict[str, Any]) -> None:
        passenger = self.passengers[payload["passenger_id"]]
        self.stops[self.stop_ids.index(passenger.origin_stop_id)].queue_for(passenger.direction).append(
            passenger.passenger_id
        )

    def _bus_arrival(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        self.stop_activity[bus.bus_id] = {"boardings": 0, "alightings": 0}
        bus.status = "dwelling"
        bus.distance_km = self.stop_distances[bus.stop_index]
        bus.segment_from_km = None
        bus.segment_to_km = None
        bus.segment_entry_time_min = None
        bus.segment_total_time_min = None
        stop_id = self.stop_ids[bus.stop_index]
        is_terminal = bus.stop_index in (0, len(self.stop_ids) - 1)
        if payload.get("initial"):
            self.scheduler.schedule(time_min, "passenger_boarding", self._dispatch, {"bus_id": bus.bus_id})
            return
        if is_terminal:
            bus.trips_completed += 1
            self.scheduler.schedule(time_min, "terminal_arrival", self._dispatch, {"bus_id": bus.bus_id})
        self.scheduler.schedule(time_min, "passenger_alighting", self._dispatch, {"bus_id": bus.bus_id})
        if not is_terminal:
            self.scheduler.schedule(
                time_min,
                "passenger_boarding",
                self._dispatch,
                {"bus_id": bus.bus_id, "stop_id": stop_id},
            )

    def _passenger_alighting(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        stop_id = self.stop_ids[bus.stop_index]
        alighting = [
            passenger_id
            for passenger_id in bus.passenger_ids
            if self.passengers[passenger_id].destination_stop_id == stop_id
        ]
        for passenger_id in alighting:
            bus.passenger_ids.remove(passenger_id)
            passenger = self.passengers[passenger_id]
            passenger.alighting_time_min = time_min
            passenger.status = "completed"
            bus.total_alighted += 1
        self.stop_activity.setdefault(bus.bus_id, {"boardings": 0, "alightings": 0})[
            "alightings"
        ] += len(alighting)

    def _passenger_boarding(self, time_min: float, payload: dict[str, Any]) -> None:
        dwell_min = self._board_waiting_passengers(time_min, payload)
        self.scheduler.schedule(
            time_min + dwell_min,
            "dwell_end",
            self._dispatch,
            {"bus_id": payload["bus_id"]},
        )

    def _board_waiting_passengers(self, time_min: float, payload: dict[str, Any]) -> float:
        bus = self.buses[payload["bus_id"]]
        stop = self.stops[bus.stop_index]
        queue = stop.queue_for(bus.direction)
        activity = self.stop_activity.setdefault(
            bus.bus_id, {"boardings": 0, "alightings": 0}
        )
        boarded_here = 0
        while queue and bus.passenger_count < bus.capacity:
            passenger_id = queue.popleft()
            passenger = self.passengers[passenger_id]
            if passenger.status != "waiting":
                continue
            passenger.status = "boarded"
            passenger.bus_id = bus.bus_id
            passenger.boarding_time_min = time_min
            bus.passenger_ids.append(passenger_id)
            bus.total_boarded += 1
            boarded_here += 1
        activity["boardings"] += boarded_here
        if not 0 <= bus.passenger_count <= bus.capacity:
            raise RuntimeError(f"Bus capacity invariant violated for {bus.bus_id}.")
        return self._dwell_duration(boarded_here, activity["alightings"])

    def _terminal_boarding(self, time_min: float, payload: dict[str, Any]) -> None:
        dwell_min = self._board_waiting_passengers(time_min, payload)
        self.scheduler.schedule(
            time_min + dwell_min,
            "terminal_boarding_complete",
            self._dispatch,
            {"bus_id": payload["bus_id"]},
        )

    def _dwell_end(self, time_min: float, payload: dict[str, Any]) -> None:
        self.scheduler.schedule(
            time_min,
            "bus_departure",
            self._dispatch,
            {"bus_id": payload["bus_id"]},
        )

    def _terminal_arrival(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        activity = self.stop_activity.get(bus.bus_id, {"boardings": 0, "alightings": 0})
        dwell_min = self._dwell_duration(0, activity["alightings"])
        self.scheduler.schedule(
            time_min + dwell_min,
            "terminal_dwell_complete",
            self._dispatch,
            {"bus_id": bus.bus_id},
        )

    def _terminal_dwell_complete(self, time_min: float, payload: dict[str, Any]) -> None:
        self.scheduler.schedule(time_min, "layover_start", self._dispatch, payload)

    def _layover_start(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        bus.status = "layover"
        layover_min = float(self.config["fleet"]["terminal_layover_min"])
        self.scheduler.schedule(time_min + layover_min, "layover_end", self._dispatch, payload)

    def _layover_end(self, time_min: float, payload: dict[str, Any]) -> None:
        self.scheduler.schedule(time_min, "direction_reversal", self._dispatch, payload)

    def _direction_reversal(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        bus.direction = "inbound" if bus.direction == "outbound" else "outbound"
        bus.status = "dwelling"
        self.stop_activity[bus.bus_id] = {"boardings": 0, "alightings": 0}
        self.scheduler.schedule(time_min, "terminal_boarding", self._dispatch, payload)

    def _terminal_boarding_complete(self, time_min: float, payload: dict[str, Any]) -> None:
        self.scheduler.schedule(time_min, "bus_departure", self._dispatch, payload)

    def _dwell_duration(self, boarding_count: int, alighting_count: int) -> float:
        """Computes dwell time from passenger movements and normalized dwell inputs."""
        dwell = self.config["dwell"]
        return dwell_time(
            boarding_count,
            alighting_count,
            base_dwell_min=dwell["base_dwell_min"],
            boarding_time_per_passenger_min=dwell["boarding_time_per_passenger_min"],
            alighting_time_per_passenger_min=dwell["alighting_time_per_passenger_min"],
            door_count=dwell["door_count"],
        )

    def _bus_departure(self, time_min: float, payload: dict[str, Any]) -> None:
        bus = self.buses[payload["bus_id"]]
        if not 0 <= bus.passenger_count <= bus.capacity:
            raise RuntimeError(f"Bus capacity invariant violated for {bus.bus_id}.")
        next_index = get_next_stop(bus.stop_index, bus.direction, len(self.stop_ids))
        if next_index is None:
            bus.status = "finished"
            return
        segment_index = min(bus.stop_index, next_index)
        segment = self.route_data["segments"][segment_index]
        distance_km = float(segment["distance_km"])
        volume_key = "outbound_volume" if bus.direction == "outbound" else "inbound_volume"
        capacity_key = "outbound_capacity" if bus.direction == "outbound" else "inbound_capacity"
        free_flow_time_min = distance_km / float(self.config["fleet"]["operating_speed_kmh"]) * 60.0
        travel_time_min = bpr_travel_time(
            free_flow_time_min,
            float(segment[volume_key]),
            float(segment[capacity_key]),
        )
        signal_delay_min = (
            self._phase_signal_wait(
                segment_index, bus.direction, time_min + travel_time_min * 0.5
            )
            if self.phase_controlled_signals
            else self._index_signal_delay(segment_index, bus.direction)
        )
        total_time_min = travel_time_min + signal_delay_min
        from_index, to_index = bus.stop_index, next_index
        bus.status = "in_transit"
        bus.segment_from_km = self.stop_distances[from_index]
        bus.segment_to_km = self.stop_distances[to_index]
        bus.segment_entry_time_min = time_min
        bus.segment_total_time_min = total_time_min
        bus.segment_signal_position_km = (
            (self.stop_distances[from_index] + self.stop_distances[to_index]) / 2
            if self.phase_controlled_signals
            and self.signal_lookup.get((segment_index, bus.direction), self.signal_lookup.get((segment_index, None), []))
            else None
        )
        bus.segment_signal_arrival_time_min = (
            time_min + travel_time_min * 0.5
            if bus.segment_signal_position_km is not None
            else None
        )
        bus.segment_signal_release_time_min = (
            bus.segment_signal_arrival_time_min + signal_delay_min
            if bus.segment_signal_arrival_time_min is not None
            else None
        )
        bus.stop_index = next_index
        accepted = self.scheduler.schedule(
            time_min + total_time_min,
            "bus_arrival",
            self._dispatch,
            {"bus_id": bus.bus_id},
        )
        if accepted and self.phase_controlled_signals and signal_delay_min > 0:
            signal_wait_midpoint = round(
                time_min + travel_time_min * 0.5 + signal_delay_min * 0.5, 9
            )
            if (
                signal_wait_midpoint <= self.duration_min
                and signal_wait_midpoint not in self.scheduled_snapshot_timestamps
            ):
                self.scheduled_snapshot_timestamps.add(signal_wait_midpoint)
                self.scheduler.schedule(
                    signal_wait_midpoint,
                    "snapshot_sampling",
                    self._dispatch,
                    {},
                )
        if accepted:
            self.segment_traversals.append(
                {
                    "bus_id": bus.bus_id,
                    "segment_index": segment_index,
                    "from_stop_id": self.stop_ids[from_index],
                    "to_stop_id": self.stop_ids[to_index],
                    "direction": bus.direction,
                    "entry_time_min": time_min,
                    "exit_time_min": time_min + total_time_min,
                    "travel_time_min": travel_time_min,
                    "signal_delay_min": signal_delay_min,
                    "total_time_min": total_time_min,
                    "scheduled_time_min": free_flow_time_min,
                }
            )

    def _simulation_cutoff(self, time_min: float, payload: dict[str, Any]) -> None:
        del time_min, payload

    def _snapshot_sampling(self, time_min: float, payload: dict[str, Any]) -> None:
        del payload
        if time_min in self.captured_timestamps:
            raise RuntimeError(f"Snapshot timestamp {time_min} was captured more than once.")
        self.captured_timestamps.add(time_min)
        for bus in self.buses.values():
            if bus.status == "in_transit":
                assert bus.segment_from_km is not None
                assert bus.segment_to_km is not None
                assert bus.segment_entry_time_min is not None
                assert bus.segment_total_time_min is not None
                fraction = min(
                    1.0,
                    max(0.0, (time_min - bus.segment_entry_time_min) / bus.segment_total_time_min),
                )
                waiting_at_signal = False
                if bus.segment_signal_position_km is not None:
                    arrival = bus.segment_signal_arrival_time_min
                    release = bus.segment_signal_release_time_min
                    assert arrival is not None and release is not None
                    if time_min < arrival:
                        fraction = min(1.0, (time_min - bus.segment_entry_time_min) / (arrival - bus.segment_entry_time_min))
                        distance_km = bus.segment_from_km + fraction * (bus.segment_signal_position_km - bus.segment_from_km)
                    elif time_min < release:
                        distance_km = bus.segment_signal_position_km
                        waiting_at_signal = True
                    else:
                        remaining = bus.segment_total_time_min - (release - bus.segment_entry_time_min)
                        fraction = min(1.0, (time_min - release) / remaining) if remaining > 0 else 1.0
                        distance_km = bus.segment_signal_position_km + fraction * (bus.segment_to_km - bus.segment_signal_position_km)
                else:
                    distance_km = bus.segment_from_km + fraction * (bus.segment_to_km - bus.segment_from_km)
            else:
                distance_km = bus.distance_km
                waiting_at_signal = False
            position_record = {
                "time_min": time_min,
                "bus_id": bus.bus_id,
                "direction": bus.direction,
                "distance_km": distance_km,
                "status": bus.status,
                "passenger_count": bus.passenger_count,
                "capacity": bus.capacity,
                "current_stop_id": self.stop_ids[bus.stop_index]
                if bus.status != "in_transit"
                else None,
            }
            if self.phase_controlled_signals:
                position_record["waiting_at_signal"] = waiting_at_signal
            self.positions.append(position_record)
        self.queues.extend(stop.snapshot(time_min) for stop in self.stops)

    def run(self) -> dict[str, Any]:
        """Executes and serializes the complete simulation run."""
        self.scheduler.schedule(
            self.duration_min,
            "simulation_cutoff",
            self._dispatch,
            {},
        )
        number_of_samples = int(round(self.duration_min / self.sampling_interval_min))
        for sample_index in range(number_of_samples + 1):
            timestamp = round(sample_index * self.sampling_interval_min, 9)
            self.scheduled_snapshot_timestamps.add(timestamp)
            self.scheduler.schedule(timestamp, "snapshot_sampling", self._dispatch, {})
        self.env.process(self.scheduler.run_process())
        self.env.run()
        self.events.sort(key=lambda event: (event["time_min"], event["priority"], event["sequence_id"]))
        self.positions.sort(key=lambda item: (item["time_min"], item["bus_id"]))
        self.queues.sort(key=lambda item: (item["time_min"], item["stop_id"]))
        self.segment_traversals.sort(
            key=lambda item: (item["exit_time_min"], item["bus_id"], item["segment_index"])
        )
        return {
            "metadata": {
                "scenario_id": self.scenario_id,
                "run_id": self.run_id,
                "random_seed": self.random_seed,
                "duration_min": self.duration_min,
                "sampling_interval_min": self.sampling_interval_min,
                "fleet_size": len(self.buses),
                "bus_capacity": self.config["fleet"]["bus_capacity"],
                "snapshot_count_positions": len(self.positions),
                "snapshot_count_queues": len(self.queues),
            },
            "passengers": [self.passengers[key].to_dict() for key in sorted(self.passengers)],
            "buses": [self.buses[key].to_dict(self.stop_ids) for key in sorted(self.buses)],
            "events": self.events,
            "positions": self.positions,
            "queues": self.queues,
            "segment_traversals": self.segment_traversals,
        }


def _validate_task1_runtime_inputs(
    config: dict[str, Any], route_data: dict[str, Any], random_seed: int
) -> tuple[dict[str, Any], dict[str, Any], list[Passenger]]:
    """Applies TASK-2 validation plus TASK-1 fixed-horizon and topology rules."""
    normalized_config, normalized_route_data = validate_runtime_config(config, route_data)
    duration = normalized_config["simulation"]["duration_min"]
    interval = normalized_config["simulation"]["sampling_interval_min"]
    if duration != 180.0:
        raise ValueError("TASK-1 requires simulation.duration_min to equal 180.0.")
    if interval != 0.5:
        raise ValueError("TASK-1 requires simulation.sampling_interval_min to equal 0.5.")
    fleet = normalized_config["fleet"]
    for key in ("initial_positions", "departure_schedule_min"):
        if not isinstance(fleet[key], list):
            raise TypeError(f"fleet.{key} must be a list.")
    if len(fleet["initial_positions"]) != fleet["fleet_size"]:
        raise ValueError("fleet.initial_positions must contain one entry per bus.")
    if len(fleet["departure_schedule_min"]) != fleet["fleet_size"]:
        raise ValueError("fleet.departure_schedule_min must contain one entry per bus.")
    for index, (position, departure_time) in enumerate(
        zip(fleet["initial_positions"], fleet["departure_schedule_min"], strict=True)
    ):
        if isinstance(position, dict):
            stop_index = position.get("stop_index")
            direction = position.get("direction")
        else:
            stop_index = position
            direction = None
        if isinstance(stop_index, bool) or not isinstance(stop_index, int):
            raise TypeError(f"fleet.initial_positions[{index}] must identify an integer stop.")
        if not 0 <= stop_index < 20:
            raise ValueError(f"fleet.initial_positions[{index}] is out of range.")
        if direction is None and stop_index not in (0, 19):
            raise ValueError("An initial bus at an intermediate stop requires an explicit direction.")
        if direction is not None and direction not in ("outbound", "inbound"):
            raise ValueError(f"Invalid initial bus direction: {direction!r}.")
        if (stop_index == 0 and direction == "inbound") or (
            stop_index == 19 and direction == "outbound"
        ):
            raise ValueError("A bus at a terminal must point toward the route interior.")
        if isinstance(departure_time, bool) or not isinstance(departure_time, (int, float)):
            raise TypeError(f"fleet.departure_schedule_min[{index}] must be a real number.")
        if not math.isfinite(departure_time) or not 0 <= departure_time <= duration:
            raise ValueError(f"fleet.departure_schedule_min[{index}] must be within the horizon.")
    stops = normalized_route_data["stops"]
    if normalized_route_data.get("number_of_stops", len(stops)) != 20:
        raise ValueError("route_data.number_of_stops must equal 20.")
    expected_ids = [f"ST{index + 1:02d}" for index in range(20)]
    for index, stop in enumerate(stops):
        if not isinstance(stop, dict):
            raise TypeError(f"route_data.stops[{index}] must be a dict.")
        stop_index = stop.get("stop_index")
        if isinstance(stop_index, bool) or not isinstance(stop_index, int):
            raise TypeError(f"route_data.stops[{index}].stop_index must be an int.")
        if stop_index != index or stop.get("stop_id") != expected_ids[index]:
            raise ValueError("route_data.stops must be ordered ST01 through ST20.")
    segments = normalized_route_data["segments"]
    for index, segment in enumerate(segments):
        segment_index = segment.get("segment_index", index)
        if isinstance(segment_index, bool) or not isinstance(segment_index, int):
            raise TypeError(f"route_data.segments[{index}].segment_index must be an int.")
        if segment_index != index:
            raise ValueError("route_data.segments must be in segment_index order.")
        if segment.get("from_stop_id") != expected_ids[index]:
            raise ValueError(f"route_data.segments[{index}].from_stop_id is inconsistent.")
        if segment.get("to_stop_id") != expected_ids[index + 1]:
            raise ValueError(f"route_data.segments[{index}].to_stop_id is inconsistent.")
        for direction in ("outbound", "inbound"):
            free_flow = float(segment["distance_km"]) / float(
                normalized_config["fleet"]["operating_speed_kmh"]
            ) * 60.0
            volume_key = f"{direction}_volume"
            capacity_key = f"{direction}_capacity"
            travel_time = bpr_travel_time(
                free_flow, float(segment[volume_key]), float(segment[capacity_key])
            )
            if not math.isfinite(travel_time):
                raise ValueError(f"route_data.segments[{index}] produces non-finite travel time.")
    signal_values = (
        list(normalized_route_data["signals"].values())
        if isinstance(normalized_route_data["signals"], dict)
        else normalized_route_data["signals"]
    )
    for index, signal in enumerate(signal_values):
        if not isinstance(signal, dict):
            raise TypeError(f"route_data.signals[{index}] must be a dict.")
        segment_index = signal.get("segment_index")
        if isinstance(segment_index, bool) or not isinstance(segment_index, int):
            raise TypeError(f"route_data.signals[{index}].segment_index must be an int.")
        if not 0 <= segment_index < len(segments):
            raise ValueError(f"route_data.signals[{index}].segment_index is out of range.")
        direction = signal.get("direction")
        if direction not in (None, "outbound", "inbound"):
            raise ValueError(f"Invalid direction on route_data.signals[{index}].")
        delay = signal_delay(
            signal["cycle_min"], signal["green_ratio"], signal["saturation_ratio"]
        )
        if not math.isfinite(delay):
            raise ValueError(f"route_data.signals[{index}] produces non-finite delay.")
    demand = normalized_config["demand"]
    if demand["terminal_boarding_policy"] != "at_departure":
        raise ValueError("Only demand.terminal_boarding_policy='at_departure' is specified.")
    generated_passengers = PassengerGenerator(
        demand["arrival_rates_per_min"],
        demand["arrival_distribution"],
        demand["od_matrix"],
        expected_ids,
        random_seed,
        duration,
    ).generate()
    return normalized_config, normalized_route_data, generated_passengers


def run_simulation(
    config: dict[str, Any],
    route_data: dict[str, Any],
    scenario_id: str,
    run_id: str,
    random_seed: int,
) -> dict[str, Any]:
    """Runs one deterministic bus/passenger simulation and returns SimulationOutput.

    Args:
        config: Fully resolved simulation configuration.
        route_data: Fully resolved route geometry, traffic, and signal inputs.
        scenario_id: Non-empty scenario identifier such as ``"S0"``.
        run_id: Non-empty unique identifier for this run.
        random_seed: Non-boolean integer seed for an isolated run-local PRNG.

    Returns:
        A dictionary with the seven canonical SimulationOutput keys.

    Raises:
        TypeError: If arguments have invalid scalar or container types.
        ValueError: If IDs, bounds, or configuration values are invalid.
        PendingConfigurationError: If configuration contains unresolved fields.
    """
    if not isinstance(config, dict):
        raise TypeError("config must be a dict.")
    if not isinstance(route_data, dict):
        raise TypeError("route_data must be a dict.")
    if not isinstance(scenario_id, str):
        raise TypeError("scenario_id must be a str.")
    if not isinstance(run_id, str):
        raise TypeError("run_id must be a str.")
    if not scenario_id.strip():
        raise ValueError("scenario_id must not be empty.")
    if not run_id.strip():
        raise ValueError("run_id must not be empty.")
    if isinstance(random_seed, bool) or not isinstance(random_seed, int):
        raise TypeError("random_seed must be an int, not bool.")
    config_copy = copy.deepcopy(config)
    route_data_copy = copy.deepcopy(route_data)
    normalized_config, normalized_route_data, generated_passengers = _validate_task1_runtime_inputs(
        config_copy, route_data_copy, random_seed
    )
    try:
        return _Simulation(
            normalized_config,
            normalized_route_data,
            scenario_id,
            run_id,
            random_seed,
            generated_passengers,
        ).run()
    except PendingConfigurationError:
        raise
