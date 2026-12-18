"""Unit and contract tests for TASK-1: the simulation engine."""

from __future__ import annotations

import copy
import inspect
import json
import unittest
from unittest.mock import patch

import simpy

from models import PendingConfigurationError
from simulation.engine import EVENT_PRIORITY, PriorityEventScheduler, run_simulation
from simulation.passenger import Passenger
from simulation.passenger_generator import PassengerGenerator


def _valid_config() -> dict:
    """Returns a complete synthetic runtime config for isolated tests."""
    return {
        "simulation": {
            "duration_min": 180.0,
            "sampling_interval_min": 0.5,
            "base_seed": 142,
            "num_repeats": 10,
        },
        "fleet": {
            "fleet_size": 6,
            "bus_capacity": 4,
            "operating_speed_kmh": 30.0,
            "terminal_layover_min": 10.0,
            "initial_positions": [0, 0, 0, 19, 19, 19],
            "departure_schedule_min": [0.0, 10.0, 20.0, 0.0, 10.0, 20.0],
        },
        "dwell": {
            "base_dwell_s": 25.0,
            "boarding_time_per_passenger_s": 3.0,
            "alighting_time_per_passenger_s": 2.0,
            "door_count": 2,
        },
        "demand": {
            "arrival_rates_per_min": {"ST01": {"outbound": 0.05}, "ST20": {"inbound": 0.05}},
            "arrival_distribution": "poisson",
            "od_matrix": {"ST01": {"ST20": 1.0}, "ST20": {"ST01": 1.0}},
            "terminal_boarding_policy": "at_departure",
        },
    }


def _valid_route_data() -> dict:
    """Returns synthetic route geometry and traffic inputs for tests."""
    stops = [
        {"stop_index": i, "stop_id": f"ST{i + 1:02d}", "name": f"Stop {i + 1}"}
        for i in range(20)
    ]
    segments = [
        {
            "segment_index": i,
            "from_stop_id": f"ST{i + 1:02d}",
            "to_stop_id": f"ST{i + 2:02d}",
            "distance_km": 10.0 / 19.0,
            "outbound_volume": 400.0,
            "outbound_capacity": 800.0,
            "inbound_volume": 400.0,
            "inbound_capacity": 800.0,
        }
        for i in range(19)
    ]
    return {
        "route_id": "R01",
        "number_of_stops": 20,
        "total_distance_km": 10.0,
        "stops": stops,
        "segments": segments,
        "signals": [
            {
                "segment_index": 3,
                "direction": "outbound",
                "cycle_min": 1.5,
                "green_ratio": 0.5,
                "saturation_ratio": 0.6,
            }
        ],
    }


class TestPriorityEventScheduler(unittest.TestCase):
    def test_priority_order_dynamic_children_and_fifo_ties(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        observed: list[tuple[str, int]] = []

        def record(time_min, priority, sequence_id, event_type, payload):
            observed.append((payload["label"], sequence_id))
            if payload["label"] == "parent":
                scheduler.schedule(time_min, "passenger_alighting", record, {"label": "child"})

        for event_type in reversed(list(EVENT_PRIORITY)):
            if event_type == "snapshot_sampling":
                continue
            scheduler.schedule(10.0, event_type, record, {"label": event_type})
        scheduler.schedule(10.0, "bus_arrival", record, {"label": "parent"})
        scheduler.schedule(10.0, "bus_arrival", record, {"label": "same-priority-peer"})
        env.process(scheduler.run_process())
        env.run()

        labels = [label for label, _ in observed]
        self.assertLess(labels.index("passenger_arrival"), labels.index("bus_arrival"))
        self.assertLess(labels.index("bus_arrival"), labels.index("passenger_alighting"))
        self.assertLess(labels.index("passenger_alighting"), labels.index("passenger_boarding"))
        self.assertLess(labels.index("passenger_boarding"), labels.index("dwell_end"))
        self.assertLess(labels.index("dwell_end"), labels.index("terminal_arrival"))
        self.assertLess(labels.index("bus_departure"), labels.index("simulation_cutoff"))
        self.assertGreater(labels.index("child"), labels.index("parent"))
        same_priority_sequences = [
            seq for label, seq in observed if label in ("parent", "same-priority-peer")
        ]
        self.assertEqual(same_priority_sequences, sorted(same_priority_sequences))

    def test_same_time_lower_priority_child_is_rejected_and_callback_state_clears(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        errors = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            if event_type == "terminal_arrival":
                with self.assertRaisesRegex(RuntimeError, "same-time lower-priority"):
                    scheduler.schedule(
                        time_min + 0.0000000004,
                        "dwell_end",
                        handler,
                        {},
                    )
                errors.append(event_type)

        scheduler.schedule(2.0, "terminal_arrival", handler, {})
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(errors, ["terminal_arrival"])
        self.assertIsNone(scheduler._active_callback)

    def test_equal_priority_dynamic_child_uses_fifo_sequence(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        seen = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            seen.append((payload["name"], sequence_id))
            if payload["name"] == "parent":
                scheduler.schedule(time_min, "layover_start", handler, {"name": "child"})

        scheduler.schedule(1.0, "layover_start", handler, {"name": "parent"})
        scheduler.schedule(1.0, "layover_start", handler, {"name": "peer"})
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual([name for name, _ in seen], ["parent", "peer", "child"])
        self.assertEqual([seq for _, seq in seen], sorted(seq for _, seq in seen))

    def test_future_lower_priority_child_is_allowed(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        seen = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            seen.append((time_min, event_type))
            if event_type == "terminal_arrival":
                self.assertTrue(
                    scheduler.schedule(time_min + 1.0, "passenger_arrival", handler, {})
                )

        scheduler.schedule(1.0, "terminal_arrival", handler, {})
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(seen, [(1.0, "terminal_arrival"), (2.0, "passenger_arrival")])

    def test_initialization_scheduling_is_exempt_from_invariant(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        seen = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            seen.append(event_type)

        self.assertTrue(scheduler.schedule(1.0, "terminal_arrival", handler, {}))
        self.assertTrue(scheduler.schedule(1.0, "passenger_arrival", handler, {}))
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(seen, ["passenger_arrival", "terminal_arrival"])

    def test_past_time_scheduling_is_rejected(self):
        env = simpy.Environment()
        env.run(until=1.0)
        scheduler = PriorityEventScheduler(env)
        observed = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            observed.append(time_min)

        self.assertFalse(scheduler.schedule(0.5, "passenger_arrival", handler, {}))
        self.assertTrue(scheduler.schedule(1.5, "passenger_arrival", handler, {}))
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(observed, [1.5])

    def test_cutoff_rejection_and_snapshot_exception_are_preserved(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        outcomes = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            if event_type == "simulation_cutoff":
                outcomes.append(scheduler.schedule(time_min, "bus_arrival", handler, {}))
                outcomes.append(
                    scheduler.schedule(time_min, "snapshot_sampling", handler, {})
                )

        scheduler.schedule(1.0, "simulation_cutoff", handler, {})
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(outcomes, [False, True])

    def test_horizon_boundaries(self):
        env = simpy.Environment()
        scheduler = PriorityEventScheduler(env)
        seen: list[float] = []

        def handler(time_min, priority, sequence_id, event_type, payload):
            seen.append(time_min)

        self.assertTrue(scheduler.schedule(179.5, "passenger_arrival", handler, {}))
        self.assertTrue(scheduler.schedule(180.0, "bus_arrival", handler, {}))
        self.assertFalse(scheduler.schedule(180.0001, "bus_arrival", handler, {}))
        env.process(scheduler.run_process())
        env.run()
        self.assertEqual(seen, [179.5, 180.0])


class TestRunSimulation(unittest.TestCase):
    def test_frozen_run_simulation_signature(self) -> None:
        self.assertEqual(
            list(inspect.signature(run_simulation).parameters),
            ["config", "route_data", "scenario_id", "run_id", "random_seed"],
        )

    def test_output_contract_snapshot_counts_and_immutability(self):
        config, route_data = _valid_config(), _valid_route_data()
        original_config, original_route = copy.deepcopy(config), copy.deepcopy(route_data)
        output = run_simulation(config, route_data, "S0", "S0_rep_00", 142)

        self.assertEqual(
            list(output),
            ["metadata", "passengers", "buses", "events", "positions", "queues", "segment_traversals"],
        )
        self.assertEqual(len(output["positions"]), 361 * 6)
        self.assertEqual(len(output["queues"]), 361 * 20)
        self.assertEqual(output["metadata"]["snapshot_count_positions"], 2166)
        self.assertEqual(output["metadata"]["snapshot_count_queues"], 7220)
        self.assertEqual(
            set(output["metadata"]),
            {
                "scenario_id", "run_id", "random_seed", "duration_min",
                "sampling_interval_min", "fleet_size", "bus_capacity",
                "snapshot_count_positions", "snapshot_count_queues",
            },
        )
        self.assertEqual(config, original_config)
        self.assertEqual(route_data, original_route)
        self.assertTrue(all(event["priority"] <= 7 for event in output["events"]))
        self.assertTrue(all(event["event_type"] != "snapshot_sampling" for event in output["events"]))
        self.assertTrue(
            all(
                set(event)
                == {
                    "event_id", "time_min", "priority", "sequence_id", "event_type",
                    "bus_id", "stop_id", "direction", "passenger_count", "capacity", "details",
                }
                for event in output["events"]
            )
        )
        self.assertTrue(
            all(
                set(position)
                == {
                    "time_min", "bus_id", "direction", "distance_km", "status",
                    "passenger_count", "capacity", "current_stop_id",
                }
                and 0 <= position["passenger_count"] <= position["capacity"]
                for position in output["positions"]
            )
        )
        self.assertTrue(
            all(
                set(queue)
                == {
                    "time_min", "stop_id", "outbound_queue_count",
                    "inbound_queue_count", "total_queue_count",
                }
                for queue in output["queues"]
            )
        )
        self.assertTrue(
            all(
                set(passenger)
                == {
                    "passenger_id", "origin_stop_id", "destination_stop_id", "direction",
                    "arrival_time_min", "boarding_time_min", "alighting_time_min", "bus_id", "status",
                }
                for passenger in output["passengers"]
            )
        )
        self.assertTrue(
            all(
                set(bus)
                == {
                    "bus_id", "capacity", "status", "direction", "current_stop_id",
                    "distance_km", "passenger_count", "total_boarded", "total_alighted", "trips_completed",
                }
                for bus in output["buses"]
            )
        )
        self.assertTrue(
            all(
                set(traversal)
                == {
                    "bus_id", "segment_index", "from_stop_id", "to_stop_id", "direction",
                    "entry_time_min", "exit_time_min", "travel_time_min", "signal_delay_min",
                    "total_time_min", "scheduled_time_min",
                }
                for traversal in output["segment_traversals"]
            )
        )
        self.assertEqual(len({(x["time_min"], x["bus_id"]) for x in output["positions"]}), 2166)
        self.assertEqual(len({(x["time_min"], x["stop_id"]) for x in output["queues"]}), 7220)
        for passenger in output["passengers"]:
            if passenger["status"] in ("waiting", "unboarded"):
                self.assertIsNone(passenger["boarding_time_min"])

    def test_seed_determinism(self):
        first = run_simulation(_valid_config(), _valid_route_data(), "S0", "same", 142)
        second = run_simulation(_valid_config(), _valid_route_data(), "S0", "same", 142)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

        config = _valid_config()
        expected_passengers = PassengerGenerator(
            config["demand"]["arrival_rates_per_min"],
            config["demand"]["arrival_distribution"],
            config["demand"]["od_matrix"],
            [f"ST{index:02d}" for index in range(1, 21)],
            999,
            180.0,
        ).generate()
        seeded_run = run_simulation(config, _valid_route_data(), "S0", "custom-seed", 999)
        expected_by_id = {
            passenger.passenger_id: passenger for passenger in expected_passengers
        }
        self.assertEqual(
            {
                passenger["passenger_id"]: (
                    passenger["origin_stop_id"],
                    passenger["destination_stop_id"],
                    passenger["direction"],
                    passenger["arrival_time_min"],
                )
                for passenger in seeded_run["passengers"]
            },
            {
                passenger_id: (
                    passenger.origin_stop_id,
                    passenger.destination_stop_id,
                    passenger.direction,
                    passenger.arrival_time_min,
                )
                for passenger_id, passenger in expected_by_id.items()
            },
        )

    def test_pending_config_rejected_and_input_type_validation(self):
        config, route_data = _valid_config(), _valid_route_data()
        config["demand"]["od_matrix"] = "[PENDING_TEAM_LEADER_APPROVAL]"
        with self.assertRaises(PendingConfigurationError):
            run_simulation(config, route_data, "S0", "run", 1)
        with self.assertRaises(TypeError):
            run_simulation({}, route_data, "S0", "run", True)
        with self.assertRaises(ValueError):
            run_simulation({}, route_data, "", "run", 1)

    def test_terminal_lifecycle_handles_all_zero_and_positive_duration_pairs(self):
        route_data = _valid_route_data()
        for dwell_s, layover_min in ((12.0, 1.0), (0.0, 1.0), (12.0, 0.0), (0.0, 0.0)):
            with self.subTest(dwell_s=dwell_s, layover_min=layover_min):
                config = _valid_config()
                config["fleet"].update(
                    {
                        "fleet_size": 1,
                        "initial_positions": [0],
                        "departure_schedule_min": [0.0],
                        "terminal_layover_min": layover_min,
                    }
                )
                config["dwell"].update(
                    {
                        "base_dwell_s": dwell_s,
                        "boarding_time_per_passenger_s": 0.0,
                        "alighting_time_per_passenger_s": 0.0,
                    }
                )
                with patch("simulation.engine.PassengerGenerator.generate", return_value=[]):
                    output = run_simulation(config, route_data, "S0", "terminal-case", 142)

                events = output["events"]
                arrivals = [e for e in events if e["event_type"] == "terminal_arrival"]
                reversals = [e for e in events if e["event_type"] == "direction_reversal"]
                boardings = [e for e in events if e["event_type"] == "terminal_boarding"]
                completions = [
                    e for e in events if e["event_type"] == "terminal_boarding_complete"
                ]
                self.assertGreaterEqual(len(arrivals), 1)
                self.assertEqual(len(arrivals), len(reversals))
                self.assertEqual(len(reversals), len(boardings))
                self.assertEqual(len(boardings), len(completions))
                self.assertTrue(
                    all(e["priority"] == 5 for e in boardings + reversals)
                )
                self.assertTrue(all(e["priority"] == 6 for e in completions))
                departures = [e for e in events if e["event_type"] == "bus_departure"]
                for completion in completions:
                    matching = [
                        e for e in departures
                        if e["bus_id"] == completion["bus_id"]
                        and e["time_min"] == completion["time_min"]
                        and e["sequence_id"] > completion["sequence_id"]
                    ]
                    self.assertEqual(len(matching), 1)

    def test_terminal_reversal_boards_new_direction_queue_only(self):
        config, route_data = _valid_config(), _valid_route_data()
        config["fleet"].update(
            {
                "fleet_size": 1,
                "initial_positions": [0],
                "departure_schedule_min": [0.0],
                "terminal_layover_min": 0.0,
            }
        )
        config["dwell"].update(
            {
                "base_dwell_s": 0.0,
                "boarding_time_per_passenger_s": 0.0,
                "alighting_time_per_passenger_s": 0.0,
            }
        )
        inbound = Passenger("P00001", "ST20", "ST01", "inbound", 0.0)
        wrong_direction = Passenger("P00002", "ST20", "ST19", "outbound", 0.0)
        with patch(
            "simulation.engine.PassengerGenerator.generate",
            return_value=[inbound, wrong_direction],
        ):
            output = run_simulation(config, route_data, "S0", "direction-queue", 142)

        passengers = {p["passenger_id"]: p for p in output["passengers"]}
        self.assertEqual(passengers["P00001"]["status"], "completed")
        self.assertGreater(passengers["P00001"]["boarding_time_min"], 0.0)
        self.assertEqual(passengers["P00002"]["status"], "waiting")
        terminal_boardings = [
            e for e in output["events"] if e["event_type"] == "terminal_boarding"
        ]
        first = next(e for e in terminal_boardings if e["stop_id"] == "ST20")
        self.assertEqual(first["direction"], "inbound")

    def test_zero_terminal_boarding_dwell_completes_before_departure(self):
        config, route_data = _valid_config(), _valid_route_data()
        config["fleet"].update(
            {
                "fleet_size": 1,
                "initial_positions": [0],
                "departure_schedule_min": [0.0],
                "terminal_layover_min": 0.0,
            }
        )
        config["dwell"].update(
            {
                "base_dwell_s": 0.0,
                "boarding_time_per_passenger_s": 0.0,
                "alighting_time_per_passenger_s": 0.0,
            }
        )
        with patch("simulation.engine.PassengerGenerator.generate", return_value=[]):
            output = run_simulation(config, route_data, "S0", "zero-terminal-board", 142)

        events = output["events"]
        boarding = next(e for e in events if e["event_type"] == "terminal_boarding")
        reversal = next(e for e in events if e["event_type"] == "direction_reversal")
        completion = next(
            e for e in events if e["event_type"] == "terminal_boarding_complete"
        )
        departure = next(
            e for e in events
            if e["event_type"] == "bus_departure"
            and e["bus_id"] == completion["bus_id"]
            and e["time_min"] == completion["time_min"]
            and e["sequence_id"] > completion["sequence_id"]
        )
        self.assertEqual(reversal["time_min"], boarding["time_min"])
        self.assertEqual(boarding["time_min"], completion["time_min"])
        self.assertEqual(completion["time_min"], departure["time_min"])
        self.assertLess(reversal["sequence_id"], boarding["sequence_id"])
        self.assertLess(boarding["sequence_id"], completion["sequence_id"])
        self.assertLess(completion["sequence_id"], departure["sequence_id"])

    def test_departure_event_contains_capacity_and_onboard_count(self):
        output = run_simulation(_valid_config(), _valid_route_data(), "S0", "run", 142)
        departures = [event for event in output["events"] if event["event_type"] == "bus_departure"]
        self.assertTrue(departures)
        self.assertTrue(all(isinstance(event["capacity"], int) for event in departures))
        self.assertTrue(all(isinstance(event["passenger_count"], int) for event in departures))
        self.assertTrue(all(0 <= bus["passenger_count"] <= bus["capacity"] for bus in output["buses"]))

    def test_cutoff_settles_arrivals_and_departures_before_final_snapshot(self):
        config, route_data = _valid_config(), _valid_route_data()
        config["fleet"]["departure_schedule_min"] = [180.0] * 6
        arrivals = [
            Passenger("P00001", "ST01", "ST20", "outbound", 180.0),
            Passenger("P00002", "ST02", "ST20", "outbound", 180.0),
        ]
        with patch("simulation.engine.PassengerGenerator.generate", return_value=arrivals):
            output = run_simulation(config, route_data, "S0", "cutoff", 142)

        by_id = {passenger["passenger_id"]: passenger for passenger in output["passengers"]}
        self.assertEqual(by_id["P00001"]["status"], "boarded")
        self.assertEqual(by_id["P00002"]["status"], "waiting")
        self.assertEqual(by_id["P00001"]["boarding_time_min"], 180.0)
        self.assertIsNone(by_id["P00002"]["boarding_time_min"])
        self.assertEqual(output["positions"][-6]["time_min"], 180.0)
        self.assertEqual(output["metadata"]["snapshot_count_positions"], 2166)

    def test_passenger_boards_travels_and_alights_with_model_dwell(self):
        config, route_data = _valid_config(), _valid_route_data()
        config["fleet"].update(
            {
                "fleet_size": 1,
                "initial_positions": [0],
                "departure_schedule_min": [0.0],
                "bus_capacity": 2,
            }
        )
        passenger = Passenger("P00001", "ST01", "ST02", "outbound", 0.0)
        with patch("simulation.engine.PassengerGenerator.generate", return_value=[passenger]):
            output = run_simulation(config, route_data, "S0", "journey", 142)

        journey = output["passengers"][0]
        self.assertEqual(journey["status"], "completed")
        self.assertEqual(journey["boarding_time_min"], 0.0)
        self.assertGreater(journey["alighting_time_min"], journey["boarding_time_min"])
        self.assertEqual(output["buses"][0]["total_boarded"], 1)
        self.assertEqual(output["buses"][0]["total_alighted"], 1)
        outbound_signal_traversal = [
            segment
            for segment in output["segment_traversals"]
            if segment["segment_index"] == 3 and segment["direction"] == "outbound"
        ]
        self.assertTrue(outbound_signal_traversal)
        self.assertGreater(outbound_signal_traversal[0]["signal_delay_min"], 0.0)


if __name__ == "__main__":
    unittest.main()

