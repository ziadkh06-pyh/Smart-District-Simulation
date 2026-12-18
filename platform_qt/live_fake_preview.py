"""Deterministic fake preview controller (Phase 4, Stage 4).

Generates representative snapshots following the real
``LiveSimulationSnapshot`` field contract (duck-typed frozen
dataclasses with the same fields) so the Qt viewer can be exercised
end-to-end without SUMO/TraCI. This module never imports the worker
or TraCI. Vehicles travel along real lane shapes from the parsed
network; all motion is a deterministic function of simulation time.
Every published snapshot is a fresh object; its nested ``tls_states``
dict is built at publication and never mutated afterwards.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ._bundle import load_viewer_module

_parser = load_viewer_module("sumo_network_parser")


@dataclass(frozen=True)
class FakeVehicleFrame:
    veh_id: str
    vtype: str
    is_bus: bool
    wx: float
    wy: float
    hx: float
    hy: float
    speed_mps: float
    length_m: float
    width_m: float


@dataclass(frozen=True)
class FakePersonFrame:
    person_id: str
    wx: float
    wy: float


@dataclass(frozen=True)
class FakePassengerSnapshot:
    """Illustrative fake-only passenger totals; never sourced from SUMO."""

    waiting_pax: int
    onboard_pax: int


@dataclass(frozen=True)
class FakeTlsFrame:
    tls_id: str
    ryg_state: str
    phase_idx: int


@dataclass(frozen=True)
class FakeSnapshot:
    sim_time_s: float
    vehicles: tuple
    tls_states: dict
    j14_fsm_state: str
    j14_hold_s: int
    j14_release_cmd: bool
    j14_fault_flag: str
    active_cars: int
    active_buses: int
    status_text: str
    walking_persons: tuple = ()
    error_msg: str | None = None
    finished: bool = False
    inserted_total: int = 0
    arrived_total: int = 0
    collisions_total: int = 0
    teleports_total: int = 0
    car_mean_speed_mps: float | None = None
    car_mean_wait_s: float | None = None
    bus_line_status: dict = field(default_factory=dict)
    passengers: FakePassengerSnapshot | None = None


@dataclass
class _Cleanup:
    terminated_verified: bool = True


class FakePreviewController:
    """Controller-interface double driven by a deterministic sim clock."""

    def __init__(self, network: Any, *, end_s: float = 7200.0, start_sim_s: float = 0.0,
                 sim_s_per_tick: float = 25.0, tick_s: float = 0.05, mode: str = "run") -> None:
        self._mode = mode
        self._network = network
        self._end_s = float(end_s)
        self._sim_time = float(start_sim_s)
        self._sim_s_per_tick = float(sim_s_per_tick)
        self._tick_s = float(tick_s)
        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._snapshot: FakeSnapshot | None = None
        self._speed_label = "2x"
        self.last_cleanup: _Cleanup | None = None
        # deterministic lane assignment: longest lanes first
        lanes = sorted(
            (lane for e in network.normal_edges for lane in e.lanes if len(lane.shape) >= 2 and lane.length_m > 30),
            key=lambda l: -l.length_m,
        )
        self._lanes = lanes

    # controller interface ---------------------------------------------------
    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def is_paused(self) -> bool:
        return self._pause_event.is_set()

    def set_speed_label(self, label: str) -> None:
        with self._lock:
            self._speed_label = label

    def get_latest_snapshot(self):
        with self._lock:
            return self._snapshot

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
        self._publish(self._build_snapshot(finished=False))
        self._thread = threading.Thread(target=self._run, name="fake-preview-worker", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._pause_event.set()

    def resume(self) -> None:
        self._pause_event.clear()

    def stop(self, join_timeout_s=8.0):
        self._stop_event.set()
        self._pause_event.clear()
        if self._thread is not None:
            self._thread.join(timeout=max(float(join_timeout_s), 0.1))
        alive = bool(self._thread and self._thread.is_alive())
        self.last_cleanup = _Cleanup(terminated_verified=not alive)
        return self.last_cleanup

    # internals --------------------------------------------------------------
    def _speed_mult(self) -> int:
        with self._lock:
            label = self._speed_label
        try:
            return max(1, int(str(label).rstrip("x")))
        except ValueError:
            return 2

    def _on_lane(self, lane, dist_m: float):
        length = lane.length_m
        d = dist_m % length if length > 0 else 0.0
        return _parser.sample_polyline_at(lane.shape, d, length)

    def _build_snapshot(self, *, finished: bool) -> FakeSnapshot:
        t = self._sim_time
        vehicles: list[FakeVehicleFrame] = []
        # 6 cars on lanes 0..5, staggered offsets/speeds (deterministic)
        for i in range(6):
            lane = self._lanes[i % len(self._lanes)]
            dist = i * 137.0 + t * (6.0 + (i % 3))
            wx, wy, tx, ty = self._on_lane(lane, dist)
            vehicles.append(FakeVehicleFrame(f"car_{i}", "car", False, wx, wy, tx, ty,
                                             6.0 + (i % 3), 4.5, 1.85))
        # one bus per line on lanes 6,7,8
        bus_speeds = {}
        for k, line in enumerate(("B1", "B2", "B3")):
            lane = self._lanes[(6 + k) % len(self._lanes)]
            dist = k * 211.0 + t * 5.0
            wx, wy, tx, ty = self._on_lane(lane, dist)
            vehicles.append(FakeVehicleFrame(f"{line}_1", "smart_bus", True, wx, wy, tx, ty,
                                             5.0, 12.0, 2.55))
            bus_speeds[line] = (1, 5.0)
        tls_states = {}
        for idx, tid in enumerate(sorted(self._network.tls_links or {})):
            ch = ("G", "y", "r")[(int(t // 25) + idx) % 3]
            tls_states[tid] = FakeTlsFrame(tid, ch * 32, int(t // 25) % 3)
        persons = []
        for i in range(3):
            lane = self._lanes[(9 + i) % len(self._lanes)]
            wx, wy, _tx, _ty = self._on_lane(lane, i * 53.0 + t * 1.2)
            persons.append(FakePersonFrame(f"walker_{i}", wx, wy))
        return FakeSnapshot(
            sim_time_s=t,
            vehicles=tuple(vehicles),
            tls_states=tls_states,
            j14_fsm_state="HOLD" if (int(t // 60) % 2 == 0) else "NORMAL_CYCLE",
            j14_hold_s=12 if int(t // 60) % 2 == 0 else 0,
            j14_release_cmd=False,
            j14_fault_flag="NONE",
            active_cars=6,
            active_buses=3,
            status_text="Completed" if finished else "Running",
            walking_persons=tuple(persons),
            finished=finished,
            inserted_total=int(t // 10),
            arrived_total=int(t // 15),
            car_mean_speed_mps=7.5,
            car_mean_wait_s=2.0,
            bus_line_status=bus_speeds,
            passengers=FakePassengerSnapshot(
                waiting_pax=8 + int(t // 60) % 5,
                onboard_pax=12 + int(t // 45) % 7,
            ),
        )

    def _publish(self, snap: FakeSnapshot) -> None:
        with self._lock:
            self._snapshot = snap

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if self._pause_event.is_set():
                time.sleep(0.005)
                continue
            self._sim_time += self._sim_s_per_tick * self._speed_mult()
            if self._mode == "error" and self._sim_time >= 75.0:
                snap = self._build_snapshot(finished=True)
                import dataclasses

                self._publish(dataclasses.replace(
                    snap, error_msg="FakeWorkerError: boom", status_text="Error"))
                break
            if self._sim_time >= self._end_s:
                self._sim_time = self._end_s
                self._publish(self._build_snapshot(finished=True))
                break
            self._publish(self._build_snapshot(finished=False))
            time.sleep(self._tick_s)
        with self._lock:
            self._running = False
        if self.last_cleanup is None:
            self.last_cleanup = _Cleanup(True)


def make_fake_preview_factory(network: Any, **kwargs):
    """Return a zero-arg factory producing a fresh deterministic fake."""
    return lambda: FakePreviewController(network, **kwargs)
