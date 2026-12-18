"""Live SUMO/TraCI worker thread and snapshot extractor for the 2D viewer.

Supports the three inventoried network profiles (defaulting to j2_accepted_v5),
wires J2, J5/J10, and J14 supervisors safely, emits per-run XML outputs, and
publishes thread-safe LiveSimulationSnapshot telemetry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import statistics
import math
import sys
import threading
import time
from typing import Any

VIEWER_DIR = Path(__file__).resolve().parent
V5_ROOT = VIEWER_DIR.parent
HARDENING_DIR = V5_ROOT / "v5_b0_hardening"
J2_PROTO_DIR = V5_ROOT / "v5_b1_2_j2_prototype"
FULL_VAL_DIR = V5_ROOT / "v5_full_validation"
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
PREVIEW_INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
RUN_OUTPUTS_ROOT = VIEWER_DIR / "run_outputs"

for p in (
    str(HARDENING_DIR),
    str(J2_PROTO_DIR),
    str(FULL_VAL_DIR),
    str(PILOT_DIR),
    r"C:\Program Files\SUMO\tools",
):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j14_clearance_supervisor_hardened import J14ClearanceSupervisor  # noqa: E402
from j2_clearance_supervisor import J2ClearanceSupervisor  # noqa: E402
from j5_j10_v5a_controller import V5AJ5J10Supervisor  # noqa: E402
from sumo_traci_runner import CleanupResult, SupervisedRunResult, run_supervised_sumo  # noqa: E402

from network_profiles import (  # noqa: E402
    DEFAULT_PROFILE_ID,
    NETWORK_PROFILES,
    NetworkProfile,
    get_network_profile,
)
from sumo_network_parser import sumo_angle_to_world_heading, sumo_to_world  # noqa: E402
from sumo_passenger_tracker import (  # noqa: E402
    FinalizedPassengerSummary,
    LivePassengerSnapshot,
    PassengerStepObservation,
    PassengerTracker,
)
import xml.etree.ElementTree as ET


SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")
TLS_IDS: tuple[str, ...] = ("J3", "J5", "J6", "J9", "J10", "J14")
SCENARIO_FILES: dict[str, str] = {
    "S1": "routes_S1_low.rou.xml",
    "S2": "routes_S2_normal.rou.xml",
    "S3": "routes_S3_peak.rou.xml",
    "S4": "routes_S4_oversat.rou.xml",
    "F3": "routes_F3_fullday.rou.xml",
}

# Per-scenario bus schedule file (additive: baseline looping fleet remains
# the default for S1-S4; F3 uses the validated 111-duty full-day schedule).
BUS_ROUTE_FILES: dict[str, str] = {
    "F3": "bus_routes_fullday.rou.xml",
}
BASELINE_BUS_ROUTE_FILE = "bus_routes_e4j_p0.rou.xml"


def bus_routes_path_for_scenario(
    scenario: str, inputs_dir: Path = PREVIEW_INPUTS_DIR
) -> Path:
    """Resolve the bus routes file for a scenario (baseline by default)."""
    return Path(inputs_dir) / BUS_ROUTE_FILES.get(scenario, BASELINE_BUS_ROUTE_FILE)

# Playback pacing only (wall-clock delay per 1 s simulation step; the
# simulation step length and semantics are unchanged). A full run is
# 7200 steps (end_s default) and the target duration at 1x is 300 s, so
# the 1x interval is 300/7200 s per step; other speeds scale inversely.
# The pacing loop compensates for per-step compute time, so intervals are
# targets: if compute exceeds the interval the run is compute-bound
# (slower, still correct) rather than dropping steps.
_RUN_STEPS_TARGET: float = 7200.0
_BASE_INTERVAL_S: float = 300.0 / _RUN_STEPS_TARGET  # 1x interval per step
SPEED_STEP_DELAYS_S: dict[str, float] = {
    "1x": _BASE_INTERVAL_S,
    "2x": _BASE_INTERVAL_S / 2.0,
    "5x": _BASE_INTERVAL_S / 5.0,
    "10x": _BASE_INTERVAL_S / 10.0,
}


class _ViewerStopRequested(Exception):
    """Internal control exception to exit run_supervised_sumo cleanly."""


class _ConnTraCIAdapter:
    """Expose TraCI exceptions alongside a labeled Connection object."""

    TraCIException = traci.TraCIException
    FatalTraCIError = traci.FatalTraCIError

    def __init__(self, conn: Any) -> None:
        self.trafficlight = conn.trafficlight
        self.lane = conn.lane
        self.vehicle = conn.vehicle
        self.lanearea = conn.lanearea


@dataclass(frozen=True)
class LiveVehicleFrame:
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
class LivePersonFrame:
    person_id: str
    wx: float
    wy: float


@dataclass(frozen=True)
class LiveTlsFrame:
    tls_id: str
    ryg_state: str
    phase_idx: int


@dataclass
class _SimCounters:
    inserted_total: int = 0
    arrived_total: int = 0
    car_departures: int = 0
    car_arrivals: int = 0
    bus_departures: int = 0
    bus_arrivals: int = 0
    collisions_total: int = 0
    teleports_total: int = 0


@dataclass(frozen=True)
class LiveSimulationSnapshot:
    sim_time_s: float
    vehicles: tuple[LiveVehicleFrame, ...]
    tls_states: dict[str, LiveTlsFrame]
    j14_fsm_state: str
    j14_hold_s: int
    j14_release_cmd: bool
    j14_fault_flag: str
    active_cars: int
    active_buses: int
    status_text: str
    walking_persons: tuple[LivePersonFrame, ...] = ()
    error_msg: str | None = None
    finished: bool = False
    profile_id: str = DEFAULT_PROFILE_ID
    inserted_total: int = 0
    arrived_total: int = 0
    collisions_total: int = 0
    teleports_total: int = 0
    car_mean_speed_mps: float | None = None
    car_mean_wait_s: float | None = None
    bus_line_status: dict[str, tuple[int, float | None]] = field(default_factory=dict)
    j2_fsm_state: str = "N/A"
    j2_clean_releases: int = 0
    j2_holds_triggered: int = 0
    j2_unsafe_releases: int = 0
    j5_mode: str = "Fixed-Time"
    j10_mode: str = "Fixed-Time"
    j14_holds_triggered: int = 0
    j14_unsafe_blocked: int = 0
    run_dir: str | None = None
    passengers: LivePassengerSnapshot | None = None
    passenger_error: str | None = None
    passenger_query_elapsed_s: float | None = None
    passenger_tracker_elapsed_s: float | None = None
    car_departures: int = 0
    car_arrivals: int = 0
    bus_departures: int = 0
    bus_arrivals: int = 0


def is_bus_vehicle(veh_id: str, vtype: str) -> bool:
    """Identify Smart District buses deterministically from vType or bus ID."""
    vt = (vtype or "").lower()
    if vt == "smart_bus" or "bus" in vt:
        return True
    return veh_id.startswith(("B1_", "B2_", "B3_"))


def _safe_sim_count(sim_api: Any, method_name: str) -> int:
    fn = getattr(sim_api, method_name, None)
    if fn is None:
        return 0
    try:
        return int(fn())
    except Exception:
        return 0


def _write_profile_detectors(run_dir: Path, profile: NetworkProfile) -> list[str]:
    """Write isolated per-run detector XML files without touching source inputs."""
    run_dir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []

    if profile.enable_j14:
        j14_dst = run_dir / "j14_detectors.add.xml"
        j14_dst.write_text(
            (PREVIEW_INPUTS_DIR / "j14_detectors.add.xml")
            .read_text(encoding="utf-8")
            .replace("../outputs/det_j14_preview_out.xml", "det_j14_out.xml"),
            encoding="utf-8",
        )
        files.append(str(j14_dst))

    if profile.enable_j2:
        if profile.det_j2_app_pos is None or profile.det_j2_app_end_pos is None:
            raise ValueError(f"Profile {profile.profile_id!r} enables J2 without detector bounds")
        j2_dst = run_dir / "j2_detectors.add.xml"
        j2_dst.write_text(
            "<additional>\n"
            f'    <laneAreaDetector id="det_J2_app_R14" lane="R14_J3_J2_0" pos="{profile.det_j2_app_pos}" '
            f'endPos="{profile.det_j2_app_end_pos}" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
            '    <laneAreaDetector id="det_J2_exit_R05" lane="R05_J2_J5_0" pos="0.00" endPos="3.00" '
            'vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
            "</additional>\n",
            encoding="utf-8",
        )
        files.append(str(j2_dst))

    if profile.enable_j5_j10:
        j5_dst = run_dir / "j5_j10_detectors.add.xml"
        j5_dst.write_text((PILOT_DIR / "j5_j10_detectors_template.add.xml").read_text(encoding="utf-8"), encoding="utf-8")
        files.append(str(j5_dst))

    return files


def validate_passenger_route_xml(passenger_route_xml: Path | None) -> Path:
    """Validate opt-in passenger demand XML before launching SUMO.

    Raises FileNotFoundError or ValueError so missing/invalid passenger input
    fails fast instead of silently running an empty passenger simulation.
    """
    if passenger_route_xml is None:
        raise ValueError("passenger_route_xml is required when enable_passengers=True")
    path = Path(passenger_route_xml)
    if not path.is_file():
        raise FileNotFoundError(f"Passenger demand XML not found: {path}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"Invalid passenger demand XML {path}: {exc}") from exc
    if root.tag != "routes":
        raise ValueError(f"Expected <routes> root in passenger demand XML {path}, got <{root.tag}>")
    if root.find("person") is None and root.find("personFlow") is None:
        raise ValueError(f"Passenger demand XML {path} contains no <person> or <personFlow> definitions")
    return path


def _load_stop_ids(stops_xml: Path) -> tuple[str, ...]:
    if not stops_xml.is_file():
        return ()
    try:
        root = ET.parse(stops_xml).getroot()
        return tuple(s.attrib["id"] for s in root.findall("busStop") if "id" in s.attrib)
    except Exception:
        return ()


def collect_passenger_observation(
    sim_t: float,
    conn: Any,
    *,
    stop_ids: tuple[str, ...],
    active_bus_ids: tuple[str, ...],
) -> tuple[PassengerStepObservation, list[str], int]:
    """Collect normalized passenger observations from verified TraCI APIs.

    Returns ``(observation, errors, traci_call_count)``. Individual channel
    failures set that channel to ``None`` (never fake ``0``) without aborting
    vehicle simulation.
    """
    errors: list[str] = []
    calls = 0

    departed_ids: tuple[str, ...] | None = None
    arrived_ids: tuple[str, ...] | None = None
    active_ids: tuple[str, ...] | None = None
    waiting_by_stop: dict[str, tuple[str, ...]] | None = None
    bus_occ_counts: dict[str, int] | None = None
    onboard_by_bus: dict[str, tuple[str, ...]] | None = None

    sim_api = getattr(conn, "simulation", None)
    if sim_api is not None:
        dep_fn = getattr(sim_api, "getDepartedPersonIDList", None)
        if dep_fn is not None:
            try:
                departed_ids = tuple(str(p) for p in dep_fn())
                calls += 1
            except Exception as exc:
                errors.append(f"getDepartedPersonIDList:{exc}")
        arr_fn = getattr(sim_api, "getArrivedPersonIDList", None)
        if arr_fn is not None:
            try:
                arrived_ids = tuple(str(p) for p in arr_fn())
                calls += 1
            except Exception as exc:
                errors.append(f"getArrivedPersonIDList:{exc}")

    person_api = getattr(conn, "person", None)
    if person_api is not None:
        id_fn = getattr(person_api, "getIDList", None)
        if id_fn is not None:
            try:
                active_ids = tuple(str(p) for p in id_fn())
                calls += 1
            except Exception as exc:
                errors.append(f"person.getIDList:{exc}")

    bs_api = getattr(conn, "busstop", None)
    if bs_api is not None and stop_ids:
        pids_fn = getattr(bs_api, "getPersonIDs", None)
        if pids_fn is not None:
            tmp_wait: dict[str, tuple[str, ...]] = {}
            bs_ok = True
            for sid in stop_ids:
                try:
                    tmp_wait[sid] = tuple(str(p) for p in pids_fn(sid))
                    calls += 1
                except Exception as exc:
                    errors.append(f"busstop.getPersonIDs({sid}):{exc}")
                    bs_ok = False
                    break
            if bs_ok:
                waiting_by_stop = tmp_wait

    veh_api = getattr(conn, "vehicle", None)
    if veh_api is not None:
        pnum_fn = getattr(veh_api, "getPersonNumber", None)
        if pnum_fn is not None:
            tmp_occ: dict[str, int] = {}
            occ_ok = True
            for bid in active_bus_ids:
                try:
                    tmp_occ[bid] = int(pnum_fn(bid))
                    calls += 1
                except Exception as exc:
                    errors.append(f"vehicle.getPersonNumber({bid}):{exc}")
                    occ_ok = False
                    break
            if occ_ok:
                bus_occ_counts = tmp_occ

        # Use vehicle.getPersonIDList ONLY if supported; fall back cleanly to aggregate counts
        pid_list_fn = getattr(veh_api, "getPersonIDList", None)
        if pid_list_fn is not None:
            tmp_onboard: dict[str, tuple[str, ...]] = {}
            pid_ok = True
            for bid in active_bus_ids:
                try:
                    tmp_onboard[bid] = tuple(str(p) for p in pid_list_fn(bid))
                    calls += 1
                except Exception:
                    pid_ok = False
                    break
            if pid_ok:
                onboard_by_bus = tmp_onboard

    obs = PassengerStepObservation(
        sim_time_s=float(sim_t),
        departed_person_ids=departed_ids,
        arrived_person_ids=arrived_ids,
        active_person_ids=active_ids,
        waiting_by_stop=waiting_by_stop,
        bus_occupancy_counts=bus_occ_counts,
        onboard_by_bus=onboard_by_bus,
    )
    return obs, errors, calls


def extract_live_snapshot(
    sim_t: float,
    conn: Any,
    sup_snap: Any,
    *,
    j14_sup: Any | None = None,
    j2_sup: Any | None = None,
    j5j10_sup: Any | None = None,
    counters: _SimCounters | None = None,
    profile: NetworkProfile | None = None,
    run_dir: Path | None = None,
    passenger_tracker: PassengerTracker | None = None,
    stop_ids: tuple[str, ...] = (),
) -> LiveSimulationSnapshot:
    """Read live vehicles, headings, speeds, waits, TLS states, and supervisor telemetry."""
    vehicles: list[LiveVehicleFrame] = []
    walking_persons: list[LivePersonFrame] = []
    active_buses = 0
    active_cars = 0
    car_speeds: list[float] = []
    car_waits: list[float] = []
    bus_speeds: dict[str, list[float]] = {"B1": [], "B2": [], "B3": []}

    veh_api = conn.vehicle
    for vid in veh_api.getIDList():
        vtype = str(veh_api.getTypeID(vid))
        sx, sy = veh_api.getPosition(vid)
        angle_deg = float(veh_api.getAngle(vid))
        speed_mps = float(veh_api.getSpeed(vid))
        wait_fn = getattr(veh_api, "getWaitingTime", None)
        wait_s = float(wait_fn(vid)) if wait_fn is not None else 0.0

        wx, wy = sumo_to_world(sx, sy)
        hx, hy = sumo_angle_to_world_heading(angle_deg)
        bus_flag = is_bus_vehicle(vid, vtype)
        if bus_flag:
            active_buses += 1
            length_m, width_m = 12.0, 2.55
            line = str(vid)[:2]
            if line in bus_speeds:
                bus_speeds[line].append(speed_mps)
        else:
            active_cars += 1
            length_m, width_m = 4.5, 1.85
            car_speeds.append(speed_mps)
            car_waits.append(wait_s)

        vehicles.append(
            LiveVehicleFrame(
                veh_id=str(vid),
                vtype=vtype,
                is_bus=bus_flag,
                wx=wx,
                wy=wy,
                hx=hx,
                hy=hy,
                speed_mps=speed_mps,
                length_m=length_m,
                width_m=width_m,
            )
        )

    # Visualize only people SUMO currently reports in a walking or foot-access
    # stage. Waiting and driving-stage people are omitted from the pedestrian layer.
    person_api = getattr(conn, "person", None)
    person_ids_fn = getattr(person_api, "getIDList", None)
    person_stage_fn = getattr(person_api, "getStage", None)
    person_position_fn = getattr(person_api, "getPosition", None)
    walking_stage = getattr(getattr(traci, "constants", None), "STAGE_WALKING", 2)
    access_stage = getattr(getattr(traci, "constants", None), "STAGE_ACCESS", 4)
    if person_ids_fn is not None and person_stage_fn is not None and person_position_fn is not None:
        try:
            person_ids = tuple(str(pid) for pid in person_ids_fn())
        except Exception:
            person_ids = ()
        for person_id in person_ids:
            try:
                stage = person_stage_fn(person_id, 0)
                if getattr(stage, "stageType", None) not in (walking_stage, access_stage):
                    continue
                sx, sy = person_position_fn(person_id)
                sx, sy = float(sx), float(sy)
                if not math.isfinite(sx) or not math.isfinite(sy) or (sx == -1073741824.0 and sy == -1073741824.0):
                    continue
                wx, wy = sumo_to_world(sx, sy)
                walking_persons.append(LivePersonFrame(person_id=person_id, wx=wx, wy=wy))
            except Exception:
                # A transient per-person TraCI failure must not affect the run
                # or create a guessed position in the view.
                continue

    tls_list = profile.tls_ids if profile is not None else TLS_IDS
    tls_states: dict[str, LiveTlsFrame] = {}
    for tl_id in tls_list:
        try:
            ryg = str(conn.trafficlight.getRedYellowGreenState(tl_id))
            phase = int(conn.trafficlight.getPhase(tl_id))
            tls_states[tl_id] = LiveTlsFrame(tls_id=tl_id, ryg_state=ryg, phase_idx=phase)
        except Exception:
            continue

    if counters is not None and hasattr(conn, "simulation"):
        sim_api = conn.simulation
        counters.inserted_total += _safe_sim_count(sim_api, "getDepartedNumber")
        counters.arrived_total += _safe_sim_count(sim_api, "getArrivedNumber")
        for name, method in (("departures", "getDepartedIDList"), ("arrivals", "getArrivedIDList")):
            fn = getattr(sim_api, method, None)
            if fn is None:
                continue
            try:
                ids = tuple(str(vid) for vid in fn())
            except Exception:
                continue
            for vid in ids:
                if vid.startswith(("B1_", "B2_", "B3_")):
                    setattr(counters, f"bus_{name}", getattr(counters, f"bus_{name}") + 1)
                else:
                    setattr(counters, f"car_{name}", getattr(counters, f"car_{name}") + 1)
        counters.teleports_total += _safe_sim_count(sim_api, "getStartingTeleportNumber")
        counters.collisions_total += _safe_sim_count(sim_api, "getCollidingVehiclesNumber") // 2

    bus_line_status = {
        line: (len(spds), round(sum(spds) / len(spds), 2) if spds else None)
        for line, spds in bus_speeds.items()
    }

    j2_sum = j2_sup.summary() if j2_sup is not None else {}
    j14_stats = dict(getattr(j14_sup, "stats", {}) or {})
    j5j10_sum = j5j10_sup.summary() if j5j10_sup is not None else {}

    def _adaptive_label(key: str) -> str:
        if key not in j5j10_sum:
            return "Fixed-Time"
        info = j5j10_sum[key]
        return f"Adaptive (ext={info.get('extensions', 0)}, skip={info.get('skipped_transitions', 0)})"

    pax_snap: LivePassengerSnapshot | None = None
    pax_err: str | None = None
    pax_query_elapsed_s: float | None = None
    pax_tracker_elapsed_s: float | None = None
    if passenger_tracker is not None:
        active_bus_ids = tuple(v.veh_id for v in vehicles if v.is_bus)
        try:
            query_t0 = time.perf_counter()
            obs, q_errors, _calls = collect_passenger_observation(
                sim_t,
                conn,
                stop_ids=stop_ids,
                active_bus_ids=active_bus_ids,
            )
            pax_query_elapsed_s = time.perf_counter() - query_t0
            tracker_t0 = time.perf_counter()
            pax_snap = passenger_tracker.update(obs)
            pax_tracker_elapsed_s = time.perf_counter() - tracker_t0
            if q_errors:
                pax_err = "; ".join(q_errors[:3])
        except Exception as exc:
            pax_snap = None
            pax_err = f"passenger_tracker_error:{exc}"

    return LiveSimulationSnapshot(
        sim_time_s=float(sim_t),
        vehicles=tuple(vehicles),
        walking_persons=tuple(walking_persons),
        tls_states=tls_states,
        j14_fsm_state=str(getattr(sup_snap, "fsm_state", "UNKNOWN")),
        j14_hold_s=int(getattr(sup_snap, "t_hold", 0)),
        j14_release_cmd=bool(getattr(sup_snap, "release_cmd", False)),
        j14_fault_flag=str(getattr(sup_snap, "fault_flag", "NONE")),
        active_cars=active_cars,
        active_buses=active_buses,
        status_text="Running",
        profile_id=profile.profile_id if profile is not None else DEFAULT_PROFILE_ID,
        inserted_total=counters.inserted_total if counters is not None else 0,
        arrived_total=counters.arrived_total if counters is not None else 0,
        collisions_total=counters.collisions_total if counters is not None else 0,
        teleports_total=counters.teleports_total if counters is not None else 0,
        car_mean_speed_mps=round(sum(car_speeds) / len(car_speeds), 2) if car_speeds else None,
        car_mean_wait_s=round(sum(car_waits) / len(car_waits), 2) if car_waits else None,
        bus_line_status=bus_line_status,
        j2_fsm_state=str(j2_sum.get("fsm_state", "N/A")) if j2_sup is not None else "N/A",
        j2_clean_releases=int(j2_sum.get("clean_releases", 0)),
        j2_holds_triggered=int(j2_sum.get("holds_triggered", 0)),
        j2_unsafe_releases=int(j2_sum.get("unsafe_releases", 0)),
        j5_mode=_adaptive_label("J5") if j5j10_sup is not None else "Fixed-Time",
        j10_mode=_adaptive_label("J10") if j5j10_sup is not None else "Fixed-Time",
        j14_holds_triggered=int(j14_stats.get("holds_triggered", 0)),
        j14_unsafe_blocked=int(j14_stats.get("unsafe_release_attempts_blocked", 0)),
        run_dir=str(run_dir) if run_dir is not None else None,
        passengers=pax_snap,
        passenger_error=pax_err,
        passenger_query_elapsed_s=pax_query_elapsed_s,
        passenger_tracker_elapsed_s=pax_tracker_elapsed_s,
        car_departures=counters.car_departures if counters is not None else 0,
        car_arrivals=counters.car_arrivals if counters is not None else 0,
        bus_departures=counters.bus_departures if counters is not None else 0,
        bus_arrivals=counters.bus_arrivals if counters is not None else 0,
    )


def build_sumo_command(
    scenario: str = "S3",
    seed: int = 42,
    end_s: int = 7200,
    inputs_dir: Path = PREVIEW_INPUTS_DIR,
    log_path: Path | None = None,
    *,
    profile_id: str = DEFAULT_PROFILE_ID,
    run_dir: Path | None = None,
    capture_fcd: bool = False,
    enable_passengers: bool = False,
    passenger_route_xml: Path | None = None,
    car_demand_route_xml: Path | None = None,
) -> list[str]:
    """Build headless SUMO command for the selected profile and per-run XML outputs."""
    if scenario not in SCENARIO_FILES:
        raise ValueError(f"Unknown scenario {scenario!r}; expected one of {tuple(SCENARIO_FILES)}")
    profile = get_network_profile(profile_id)

    bus_routes = bus_routes_path_for_scenario(scenario, inputs_dir)
    car_routes = inputs_dir / SCENARIO_FILES[scenario]
    route_files_list = [str(bus_routes), str(car_routes)]
    if car_demand_route_xml is not None:
        extra_car_routes = Path(car_demand_route_xml)
        if not extra_car_routes.is_file():
            raise ValueError(f"Additional car demand route file does not exist: {extra_car_routes}")
        route_files_list.append(str(extra_car_routes))
    if enable_passengers:
        validated_pax = validate_passenger_route_xml(passenger_route_xml)
        route_files_list.append(str(validated_pax))

    if run_dir is not None:
        run_dir.mkdir(parents=True, exist_ok=True)
        add_files = [str(profile.stops_xml)] + _write_profile_detectors(run_dir, profile)
        eff_log = log_path or (run_dir / "sumo.log")
    else:
        det_file = inputs_dir / "j14_detectors.add.xml"
        add_files = [str(profile.stops_xml), str(det_file)]
        eff_log = log_path

    cmd = [
        str(SUMO_BIN),
        "--net-file", str(profile.net_xml),
        "--route-files", ",".join(route_files_list),
        "--additional-files", ",".join(add_files),
        "--begin", "0",
        "--end", str(int(end_s)),
        "--step-length", "1.0",
        "--max-depart-delay", "300",
        "--collision.action", "warn",
        "--collision.check-junctions", "true",
        "--device.rerouting.probability", "0.30",
        "--device.rerouting.period", "60",
        "--device.rerouting.adaptation-steps", "18",
        "--seed", str(int(seed)),
        "--no-step-log", "true",
    ]
    if enable_passengers:
        cmd.extend(["--pedestrian.model", "nonInteracting"])

    if run_dir is not None:
        cmd.extend([
            "--summary-output", str(run_dir / "summary.xml"),
            "--tripinfo-output", str(run_dir / "tripinfo.xml"),
            "--stop-output", str(run_dir / "stopinfo.xml"),
            "--collision-output", str(run_dir / "collisions.xml"),
        ])
        if enable_passengers:
            cmd.extend(["--personinfo-output", str(run_dir / "personinfo.xml")])
        if capture_fcd:
            cmd.extend(["--fcd-output", str(run_dir / "fcd.xml")])

    if eff_log is not None:
        eff_log.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--log", str(eff_log)])
    return cmd


class SumoLiveController:
    """Thread-safe controller running supervised SUMO + J2/J5/J10/J14 supervisors."""

    def __init__(
        self,
        *,
        profile_id: str = DEFAULT_PROFILE_ID,
        scenario: str = "S3",
        seed: int = 42,
        end_s: int = 7200,
        speed_label: str = "2x",
        inputs_dir: Path = PREVIEW_INPUTS_DIR,
        log_path: Path | None = None,
        run_dir: Path | None = None,
        capture_fcd: bool = False,
        enable_passengers: bool = False,
        passenger_route_xml: Path | None = None,
        car_demand_route_xml: Path | None = None,
    ) -> None:
        self.profile = get_network_profile(profile_id)
        self.profile_id = self.profile.profile_id
        self.scenario = scenario
        self.seed = int(seed)
        self.end_s = int(end_s)
        self.inputs_dir = Path(inputs_dir)
        self.log_path = log_path
        self.capture_fcd = bool(capture_fcd)
        self.enable_passengers = bool(enable_passengers)
        self.passenger_route_xml = Path(passenger_route_xml) if passenger_route_xml is not None else None
        self.car_demand_route_xml = Path(car_demand_route_xml) if car_demand_route_xml is not None else None
        if run_dir is not None:
            self.run_dir = Path(run_dir)
        else:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.run_dir = RUN_OUTPUTS_ROOT / f"{self.profile_id}_{self.scenario}_seed{self.seed}_{ts}"

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._step_delay_s: float = SPEED_STEP_DELAYS_S.get(speed_label, _BASE_INTERVAL_S)

        self._latest: LiveSimulationSnapshot | None = None
        self._thread: threading.Thread | None = None
        self._last_cleanup: CleanupResult | None = None
        self._last_run_result: SupervisedRunResult | None = None
        self._last_passenger_summary: FinalizedPassengerSummary | None = None
        self._step_durations_s: list[float] = []
        self._passenger_query_elapsed_s = 0.0
        self._passenger_tracker_elapsed_s = 0.0
        self._peak_waiting_queue: int | None = None
        self._peak_bus_occupancy: int | None = None
        self._is_running: bool = False

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._is_running

    @property
    def is_paused(self) -> bool:
        return self._pause_event.is_set()

    @property
    def last_cleanup(self) -> CleanupResult | None:
        with self._lock:
            return self._last_cleanup

    @property
    def last_run_result(self) -> SupervisedRunResult | None:
        """Return the immutable completion result for the latest completed run."""
        with self._lock:
            return self._last_run_result

    @property
    def run_metrics(self) -> dict[str, Any]:
        """Measured per-step, passenger, and peak-occupancy metrics for this run."""
        with self._lock:
            steps = tuple(self._step_durations_s)
            return {
                "mean_step_callback_duration_s": statistics.fmean(steps) if steps else None,
                "p95_step_callback_duration_s": sorted(steps)[max(0, int(0.95 * len(steps)) - 1)] if steps else None,
                "passenger_query_overhead_s": self._passenger_query_elapsed_s if self.enable_passengers else None,
                "tracker_overhead_s": self._passenger_tracker_elapsed_s if self.enable_passengers else None,
                "peak_waiting_queue": self._peak_waiting_queue if self.enable_passengers else None,
                "peak_bus_occupancy": self._peak_bus_occupancy if self.enable_passengers else None,
            }

    @property
    def last_passenger_summary(self) -> FinalizedPassengerSummary | None:
        with self._lock:
            return self._last_passenger_summary

    def set_speed_label(self, label: str) -> None:
        delay = SPEED_STEP_DELAYS_S.get(label, _BASE_INTERVAL_S)
        with self._lock:
            self._step_delay_s = delay

    def get_latest_snapshot(self) -> LiveSimulationSnapshot | None:
        with self._lock:
            return self._latest

    def pause(self) -> None:
        self._pause_event.set()

    def resume(self) -> None:
        self._pause_event.clear()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if self.enable_passengers:
            validate_passenger_route_xml(self.passenger_route_xml)
        self._stop_event.clear()
        self._pause_event.clear()
        with self._lock:
            self._is_running = True
            self._latest = None
            self._last_cleanup = None
            self._last_run_result = None
            self._last_passenger_summary = None
            self._step_durations_s = []
            self._passenger_query_elapsed_s = 0.0
            self._passenger_tracker_elapsed_s = 0.0
            self._peak_waiting_queue = None
            self._peak_bus_occupancy = None

        self._thread = threading.Thread(target=self._worker_main, name="sumo-live-worker", daemon=True)
        self._thread.start()

    def stop(self, join_timeout_s: float = 8.0) -> CleanupResult | None:
        self._stop_event.set()
        self._pause_event.clear()
        th = self._thread
        if th is not None and th.is_alive():
            th.join(timeout=join_timeout_s)
        with self._lock:
            return self._last_cleanup

    def _publish(self, snap: LiveSimulationSnapshot) -> None:
        with self._lock:
            self._latest = snap
            pax = snap.passengers
            if pax is not None:
                if pax.waiting_pax is not None:
                    self._peak_waiting_queue = max(self._peak_waiting_queue or 0, pax.waiting_pax)
                if pax.onboard_by_bus is not None:
                    occ = max(pax.onboard_by_bus.values(), default=0)
                    self._peak_bus_occupancy = max(self._peak_bus_occupancy or 0, occ)
                if snap.passenger_query_elapsed_s is not None:
                    self._passenger_query_elapsed_s += snap.passenger_query_elapsed_s
                if snap.passenger_tracker_elapsed_s is not None:
                    self._passenger_tracker_elapsed_s += snap.passenger_tracker_elapsed_s

    def _worker_main(self) -> None:
        sup_holder: dict[str, Any] = {"j14": None, "j2": None, "j5j10": None}
        counters = _SimCounters()
        pax_tracker: PassengerTracker | None = PassengerTracker() if self.enable_passengers else None
        stop_ids: tuple[str, ...] = _load_stop_ids(self.profile.stops_xml) if self.enable_passengers else ()
        cmd = build_sumo_command(
            scenario=self.scenario,
            seed=self.seed,
            end_s=self.end_s,
            inputs_dir=self.inputs_dir,
            log_path=self.log_path,
            profile_id=self.profile_id,
            run_dir=self.run_dir,
            capture_fcd=self.capture_fcd,
            enable_passengers=self.enable_passengers,
            passenger_route_xml=self.passenger_route_xml,
            car_demand_route_xml=self.car_demand_route_xml,
        )

        def on_step(sim_t: float, conn: Any, _proc: Any) -> None:
            step_t0 = time.perf_counter()
            if self._stop_event.is_set():
                raise _ViewerStopRequested()

            if sup_holder["j14"] is None:
                ad = _ConnTraCIAdapter(conn)
                if self.profile.enable_j14:
                    sup_holder["j14"] = J14ClearanceSupervisor(ad)
                if self.profile.enable_j2:
                    sup_holder["j2"] = J2ClearanceSupervisor(ad)
                if self.profile.enable_j5_j10:
                    sup_holder["j5j10"] = V5AJ5J10Supervisor(ad)

            j14_snap = sup_holder["j14"].step(sim_t) if sup_holder["j14"] is not None else None
            if sup_holder["j2"] is not None:
                sup_holder["j2"].step(sim_t)
            if sup_holder["j5j10"] is not None:
                sup_holder["j5j10"].step(sim_t)

            snap = extract_live_snapshot(
                sim_t,
                conn,
                j14_snap,
                j14_sup=sup_holder["j14"],
                j2_sup=sup_holder["j2"],
                j5j10_sup=sup_holder["j5j10"],
                counters=counters,
                profile=self.profile,
                run_dir=self.run_dir,
                passenger_tracker=pax_tracker,
                stop_ids=stop_ids,
            )
            self._publish(snap)
            with self._lock:
                self._step_durations_s.append(time.perf_counter() - step_t0)

            while self._pause_event.is_set():
                if self._stop_event.is_set():
                    raise _ViewerStopRequested()
                time.sleep(0.05)

            with self._lock:
                delay = self._step_delay_s
            if delay > 0.0:
                # Anchor at step start so per-step compute time counts toward
                # the pacing interval (target wall interval per step). If
                # compute already exceeded the interval, no sleep occurs and
                # the run is simply compute-bound — no steps are dropped.
                deadline = step_t0 + delay
                while time.perf_counter() < deadline:
                    if self._stop_event.is_set():
                        raise _ViewerStopRequested()
                    if self._pause_event.is_set():
                        break
                    time.sleep(min(0.02, max(0.0, deadline - time.perf_counter())))

        def _finalize_snapshot(prev: LiveSimulationSnapshot, status: str) -> LiveSimulationSnapshot:
            return LiveSimulationSnapshot(
                sim_time_s=prev.sim_time_s,
                vehicles=prev.vehicles,
                walking_persons=prev.walking_persons,
                tls_states=prev.tls_states,
                j14_fsm_state=prev.j14_fsm_state,
                j14_hold_s=prev.j14_hold_s,
                j14_release_cmd=prev.j14_release_cmd,
                j14_fault_flag=prev.j14_fault_flag,
                active_cars=prev.active_cars,
                active_buses=prev.active_buses,
                status_text=status,
                finished=True,
                profile_id=prev.profile_id,
                inserted_total=prev.inserted_total,
                arrived_total=prev.arrived_total,
                collisions_total=prev.collisions_total,
                teleports_total=prev.teleports_total,
                car_mean_speed_mps=prev.car_mean_speed_mps,
                car_mean_wait_s=prev.car_mean_wait_s,
                bus_line_status=prev.bus_line_status,
                j2_fsm_state=prev.j2_fsm_state,
                j2_clean_releases=prev.j2_clean_releases,
                j2_holds_triggered=prev.j2_holds_triggered,
                j2_unsafe_releases=prev.j2_unsafe_releases,
                j5_mode=prev.j5_mode,
                j10_mode=prev.j10_mode,
                j14_holds_triggered=prev.j14_holds_triggered,
                j14_unsafe_blocked=prev.j14_unsafe_blocked,
                run_dir=prev.run_dir,
                passengers=prev.passengers,
                passenger_error=prev.passenger_error,
                passenger_query_elapsed_s=prev.passenger_query_elapsed_s,
                passenger_tracker_elapsed_s=prev.passenger_tracker_elapsed_s,
                car_departures=prev.car_departures,
                car_arrivals=prev.car_arrivals,
                bus_departures=prev.bus_departures,
                bus_arrivals=prev.bus_arrivals,
            )

        try:
            res = run_supervised_sumo(
                cmd,
                end_time=float(self.end_s),
                on_step=on_step,
                stdout_path=self.run_dir / "sumo.stdout.log",
                stderr_path=self.run_dir / "sumo.stderr.log",
            )
            with self._lock:
                self._last_run_result = res
                self._last_cleanup = res.cleanup
                if pax_tracker is not None:
                    self._last_passenger_summary = pax_tracker.finalize()
                prev = self._latest
            if prev is not None:
                self._publish(_finalize_snapshot(prev, "Completed"))
        except _ViewerStopRequested as exc:
            cleanup = getattr(exc, "cleanup_result", None)
            with self._lock:
                self._last_cleanup = cleanup
                if pax_tracker is not None:
                    self._last_passenger_summary = pax_tracker.finalize()
                prev = self._latest
            if prev is not None:
                self._publish(_finalize_snapshot(prev, "Stopped"))
        except BaseException as exc:
            cleanup = getattr(exc, "cleanup_result", None)
            with self._lock:
                self._last_cleanup = cleanup
                if pax_tracker is not None:
                    self._last_passenger_summary = pax_tracker.finalize()
                prev = self._latest
            err_msg = f"{type(exc).__name__}: {exc}"
            self._publish(
                LiveSimulationSnapshot(
                    sim_time_s=prev.sim_time_s if prev else 0.0,
                    vehicles=(),
                    tls_states=prev.tls_states if prev else {},
                    j14_fsm_state="FAULT_HALTED",
                    j14_hold_s=0,
                    j14_release_cmd=False,
                    j14_fault_flag="CONNECTION_OR_SUPERVISOR_ERROR",
                    active_cars=0,
                    active_buses=0,
                    status_text="Error (Fail-Closed)",
                    error_msg=err_msg,
                    finished=True,
                    profile_id=self.profile_id,
                    run_dir=str(self.run_dir),
                )
            )
        finally:
            with self._lock:
                self._is_running = False
