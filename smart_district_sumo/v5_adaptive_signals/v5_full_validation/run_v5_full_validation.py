"""Full 40-pair (80-run) isolated validation harness for V5 Adaptive J5/J10."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET


VAL_DIR = Path(__file__).resolve().parent
V5_ROOT = VAL_DIR.parent
HARDENING_DIR = V5_ROOT / "v5_b0_hardening"
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
OUT_ROOT = VAL_DIR / "outputs"

SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")
SCENARIOS = {
    "S1": "routes_S1_low.rou.xml",
    "S2": "routes_S2_normal.rou.xml",
    "S3": "routes_S3_peak.rou.xml",
    "S4": "routes_S4_oversat.rou.xml",
}
SEEDS = (42, 101, 202, 303, 404, 505, 606, 707, 808, 909)

J5_APPROACHES = ("R01_J6_J5_0", "R01_J6_J5_1", "R07_J7_J5_0", "R03_J9_J5_0", "R03_J9_J5_1", "R05_J2_J5_0")
J10_APPROACHES = ("R02_J9_J10_0", "R02_J9_J10_1", "R10_J12_J10_0", "R04_J6_J10_0", "R04_J6_J10_1", "R12_J14_J10_0")
J3_APPROACHES = ("R15_J4t_J3_0", "R15_J4t_J3_1", "R06_J6_J3_0", "R06_J6_J3_1", "R14_J2_J3_0")
J14_APPROACHES = ("R18_J12_J14_0", "R19_J13_J14_0", "R12_J10_J14_0")
ALL_TRACKED_APPROACHES = set(J5_APPROACHES + J10_APPROACHES + J3_APPROACHES + J14_APPROACHES)


class _ConnTraCIAdapter:
    def __init__(self, conn):
        self.trafficlight = conn.trafficlight
        self.lane = conn.lane
        self.vehicle = conn.vehicle
        self.lanearea = conn.lanearea


def _percentile(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = (len(s) - 1) * (p / 100.0)
    lo = int(math.floor(idx))
    hi = min(len(s) - 1, int(math.ceil(idx)))
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def _write_isolated_detectors(run_dir: Path, include_j5_j10: bool) -> list[str]:
    j14_src = (INPUTS_DIR / "j14_detectors.add.xml").read_text(encoding="utf-8")
    j14_dst = run_dir / "j14_detectors.add.xml"
    j14_dst.write_text(j14_src.replace("../outputs/det_j14_preview_out.xml", "det_j14_out.xml"), encoding="utf-8")
    files = [str(INPUTS_DIR / "busStops.add.xml"), str(j14_dst)]
    if include_j5_j10:
        j5_src = (PILOT_DIR / "j5_j10_detectors_template.add.xml").read_text(encoding="utf-8")
        j5_dst = run_dir / "j5_j10_detectors.add.xml"
        j5_dst.write_text(j5_src, encoding="utf-8")
        files.append(str(j5_dst))
    return files


def _run_single(task: tuple[str, str, int]) -> dict:
    arm, scenario, seed = task
    for p in (str(VAL_DIR), str(HARDENING_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
        if p not in sys.path:
            sys.path.insert(0, p)

    import traci
    from j14_clearance_supervisor_hardened import J14ClearanceSupervisor
    from j5_j10_v5a_controller import V5AJ5J10Supervisor
    from sumo_traci_runner import run_supervised_sumo

    _ConnTraCIAdapter.TraCIException = traci.TraCIException
    _ConnTraCIAdapter.FatalTraCIError = traci.FatalTraCIError

    run_dir = OUT_ROOT / f"{arm}_{scenario}_seed{seed}"
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics_json = run_dir / "metrics.json"
    if metrics_json.exists():
        return json.loads(metrics_json.read_text(encoding="utf-8"))

    net_file = INPUTS_DIR / "smart_district_e4j.net.xml"
    bus_routes = INPUTS_DIR / "bus_routes_e4j_p0.rou.xml"
    car_routes = INPUTS_DIR / SCENARIOS[scenario]
    add_files = _write_isolated_detectors(run_dir, include_j5_j10=(arm == "adaptive"))

    summary_xml = run_dir / "summary.xml"
    tripinfo_xml = run_dir / "tripinfo.xml"
    collision_xml = run_dir / "collisions.xml"
    fcd_xml = run_dir / "fcd.xml"
    log_file = run_dir / "sumo.log"

    cmd = [
        str(SUMO_BIN),
        "--net-file", str(net_file),
        "--route-files", f"{bus_routes},{car_routes}",
        "--additional-files", ",".join(add_files),
        "--begin", "0",
        "--end", "7200",
        "--step-length", "1.0",
        "--max-depart-delay", "300",
        "--collision.action", "warn",
        "--collision.check-junctions", "true",
        "--collision-output", str(collision_xml),
        "--summary-output", str(summary_xml),
        "--tripinfo-output", str(tripinfo_xml),
        "--fcd-output", str(fcd_xml),
        "--device.rerouting.probability", "0.30",
        "--device.rerouting.period", "60",
        "--device.rerouting.adaptation-steps", "18",
        "--seed", str(seed),
        "--no-step-log", "true",
        "--log", str(log_file),
    ]

    holder: dict = {"j14": None, "j5j10": None}

    def on_step(sim_t: float, conn, _proc) -> None:
        if holder["j14"] is None:
            ad = _ConnTraCIAdapter(conn)
            holder["j14"] = J14ClearanceSupervisor(ad)
            if arm == "adaptive":
                holder["j5j10"] = V5AJ5J10Supervisor(ad)
        holder["j14"].step(sim_t)
        if holder["j5j10"] is not None:
            holder["j5j10"].step(sim_t)

    # Retry once if OneDrive interrupts XML flush on exit
    for attempt in range(2):
        res = run_supervised_sumo(cmd, end_time=7200.0, on_step=on_step)
        try:
            sum_root = ET.parse(summary_xml).getroot()
            ti_root = ET.parse(tripinfo_xml).getroot()
            col_root = ET.parse(collision_xml).getroot()
            break
        except ET.ParseError:
            if attempt == 1:
                raise
            holder["j14"] = None
            holder["j5j10"] = None

    steps = sum_root.findall("step")
    last_step = steps[-1] if steps else None
    loaded = int(last_step.get("loaded", "0")) if last_step is not None else 0
    inserted = int(last_step.get("inserted", "0")) if last_step is not None else 0
    ended = int(last_step.get("ended", "0")) if last_step is not None else 0
    teleports = int(last_step.get("teleports", "0")) if last_step is not None else 0
    collisions = max(int(last_step.get("collisions", "0")) if last_step is not None else 0, len(col_root.findall("collision")))

    car_durs, car_waits = [], []
    bus_durs: dict[str, list[float]] = {"B1": [], "B2": [], "B3": []}
    bus_reroutes = 0
    for ti in ti_root.findall("tripinfo"):
        dur = float(ti.get("duration", "0"))
        wt = float(ti.get("waitingTime", "0"))
        if ti.get("vType") == "smart_bus":
            bid = ti.get("id", "")[:2]
            if bid in bus_durs:
                bus_durs[bid].append(dur)
            if int(ti.get("rerouteNo", "0")) > 0:
                bus_reroutes += 1
        else:
            car_durs.append(dur)
            car_waits.append(wt)

    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = [ln for ln in log_lines if "Error:" in ln]
    warnings = [ln for ln in log_lines if "Warning:" in ln]
    emerg_braking = sum(1 for ln in warnings if "emergency braking" in ln.lower())

    # Stream-parse FCD for hard braking & junction approach waiting/queues
    prev_speed: dict[str, tuple[float, float]] = {}
    hard_brake_net = 0
    max_halted: dict[str, int] = defaultdict(int)
    junc_wait_veh_s = {"J5": 0, "J10": 0, "J3": 0, "J14": 0}
    try:
        for _ev, elem in ET.iterparse(fcd_xml, events=("end",)):
            if elem.tag != "timestep":
                continue
            t_val = float(elem.get("time", "0"))
            halted_step: dict[str, int] = defaultdict(int)
            for v in elem.findall("vehicle"):
                vid = v.get("id", "")
                spd = float(v.get("speed", "0"))
                lane = v.get("lane", "")
                if spd < 0.1 and lane in ALL_TRACKED_APPROACHES:
                    halted_step[lane] += 1
                    if lane in J5_APPROACHES:
                        junc_wait_veh_s["J5"] += 1
                    elif lane in J10_APPROACHES:
                        junc_wait_veh_s["J10"] += 1
                    elif lane in J3_APPROACHES:
                        junc_wait_veh_s["J3"] += 1
                    elif lane in J14_APPROACHES:
                        junc_wait_veh_s["J14"] += 1
                if vid in prev_speed:
                    pt, pspd = prev_speed[vid]
                    dt = t_val - pt
                    if 0.0 < dt <= 1.5 and (pspd - spd) / dt > 4.505:
                        hard_brake_net += 1
                prev_speed[vid] = (t_val, spd)
            for lid, cnt in halted_step.items():
                if cnt > max_halted[lid]:
                    max_halted[lid] = cnt
            elem.clear()
    except ET.ParseError:
        pass

    # Delete large FCD XML after extraction (keep on seed=42 S3/S4 or any safety failure)
    has_failure = collisions > 0 or teleports > 0 or bus_reroutes > 0 or bool(errors) or (ended != inserted)
    if not has_failure and not (seed == 42 and scenario in ("S3", "S4")):
        fcd_xml.unlink(missing_ok=True)
    # Remove noisy per-second detector XMLs after run
    for det_out in ("det_j14_out.xml", "det_j5_j10_out.xml"):
        (run_dir / det_out).unlink(missing_ok=True)

    j14_stats = dict(holder["j14"].stats) if holder["j14"] is not None else {}
    j5j10_sum = holder["j5j10"].summary() if holder["j5j10"] is not None else None

    out_rec = {
        "arm": arm,
        "scenario": scenario,
        "seed": seed,
        "sim_time_reached": res.sim_time_reached,
        "terminated_verified": res.cleanup.terminated_verified,
        "loaded": loaded,
        "inserted": inserted,
        "ended": ended,
        "collisions": collisions,
        "teleports": teleports,
        "bus_reroutes": bus_reroutes,
        "errors": errors,
        "warnings_count": len(warnings),
        "emerg_braking_count": emerg_braking,
        "car_mean_dur_s": round(sum(car_durs) / max(1, len(car_durs)), 3),
        "car_p50_dur_s": round(_percentile(car_durs, 50), 3),
        "car_p95_dur_s": round(_percentile(car_durs, 95), 3),
        "car_mean_wait_s": round(sum(car_waits) / max(1, len(car_waits)), 3),
        "bus_mean_dur_s": {k: round(sum(v) / max(1, len(v)), 3) for k, v in bus_durs.items()},
        "hard_brake_net": hard_brake_net,
        "junc_wait_veh_s": junc_wait_veh_s,
        "max_halted_j5": max((max_halted.get(l, 0) for l in J5_APPROACHES), default=0),
        "max_halted_j10": max((max_halted.get(l, 0) for l in J10_APPROACHES), default=0),
        "max_halted_j3": max((max_halted.get(l, 0) for l in J3_APPROACHES), default=0),
        "max_halted_j14": max((max_halted.get(l, 0) for l in J14_APPROACHES), default=0),
        "j14_stats": j14_stats,
        "adaptive_summary": j5j10_sum,
    }
    metrics_json.write_text(json.dumps(out_rec, indent=2), encoding="utf-8")
    return out_rec


def main() -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    tasks = [(arm, sc, sd) for sc in SCENARIOS for sd in SEEDS for arm in ("baseline", "adaptive")]
    results = []
    aborted = False
    abort_reason = None

    with ProcessPoolExecutor(max_workers=2) as pool:
        futs = {pool.submit(_run_single, t): t for t in tasks}
        for fut in as_completed(futs):
            res = fut.result()
            results.append(res)
            j5j10 = res.get("adaptive_summary") or {}
            skipped = (
                (j5j10.get("J5", {}).get("skipped_transitions", 0) + j5j10.get("J10", {}).get("skipped_transitions", 0))
                if j5j10
                else 0
            )
            print(
                f"[{res['arm']:8s}] {res['scenario']} seed={res['seed']:3d} | "
                f"col={res['collisions']} tel={res['teleports']} rer={res['bus_reroutes']} "
                f"end={res['ended']}/{res['inserted']} car={res['car_mean_dur_s']:.1f}s "
                f"p95={res['car_p95_dur_s']:.1f}s wait={res['car_mean_wait_s']:.1f}s skip={skipped}",
                flush=True,
            )
            # Mandatory safety gate check (stop immediately if adaptive treatment fails)
            if (
                res["collisions"] > 0
                or res["teleports"] > 0
                or res["bus_reroutes"] > 0
                or res["errors"]
                or res["ended"] != res["inserted"]
                or skipped > 0
            ):
                aborted = True
                abort_reason = f"{res['arm']} {res['scenario']} seed={res['seed']}: col={res['collisions']} tel={res['teleports']} rer={res['bus_reroutes']} end={res['ended']}/{res['inserted']} skip={skipped} err={len(res['errors'])}"
                for pending in futs:
                    pending.cancel()
                break

    results.sort(key=lambda r: (r["scenario"], r["seed"], r["arm"]))
    out_json = OUT_ROOT / "v5_full_validation_results.json"
    out_json.write_text(
        json.dumps(
            {
                "aborted": aborted,
                "abort_reason": abort_reason,
                "elapsed_s": round(time.perf_counter() - t0, 2),
                "completed_runs": len(results),
                "runs": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Done in {time.perf_counter() - t0:.1f}s | completed={len(results)}/80 | aborted={aborted} | {abort_reason}", flush=True)


if __name__ == "__main__":
    main()
