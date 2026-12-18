"""Full 40-pair (80-run) paired validation matrix for V5-B1.6 (J2 Prototype + V5 Adaptive J5/J10)."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET


PROTO_DIR = Path(__file__).resolve().parent
V5_ROOT = PROTO_DIR.parent
HARDENING_DIR = V5_ROOT / "v5_b0_hardening"
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
FULL_VAL_DIR = V5_ROOT / "v5_full_validation"
INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
OUT_ROOT = PROTO_DIR / "full_matrix_outputs"
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")

SCENARIOS = {
    "S1": "routes_S1_low.rou.xml",
    "S2": "routes_S2_normal.rou.xml",
    "S3": "routes_S3_peak.rou.xml",
    "S4": "routes_S4_oversat.rou.xml",
}
SEEDS = (42, 101, 202, 303, 404, 505, 606, 707, 808, 909)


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
    lo, hi = int(math.floor(idx)), min(len(s) - 1, int(math.ceil(idx)))
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def _write_detectors(run_dir: Path, include_j5_j10: bool) -> list[str]:
    j14_dst = run_dir / "j14_detectors.add.xml"
    j14_dst.write_text(
        (INPUTS_DIR / "j14_detectors.add.xml").read_text(encoding="utf-8").replace("../outputs/det_j14_preview_out.xml", "det_j14_out.xml"),
        encoding="utf-8",
    )
    j2_dst = run_dir / "j2_detectors.add.xml"
    j2_dst.write_text(
        "<additional>\n"
        '    <laneAreaDetector id="det_J2_app_R14" lane="R14_J3_J2_0" pos="387.40" endPos="432.40" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        '    <laneAreaDetector id="det_J2_exit_R05" lane="R05_J2_J5_0" pos="0.00" endPos="3.00" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        "</additional>\n",
        encoding="utf-8",
    )
    files = [str(INPUTS_DIR / "busStops.add.xml"), str(j14_dst), str(j2_dst)]
    if include_j5_j10:
        j5_dst = run_dir / "j5_j10_detectors.add.xml"
        j5_dst.write_text((PILOT_DIR / "j5_j10_detectors_template.add.xml").read_text(encoding="utf-8"), encoding="utf-8")
        files.append(str(j5_dst))
    return files


def _run_single(task: tuple[str, str, int]) -> dict:
    arm, scenario, seed = task
    for p in (str(PROTO_DIR), str(FULL_VAL_DIR), str(HARDENING_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
        if p not in sys.path:
            sys.path.insert(0, p)

    import traci
    from j14_clearance_supervisor_hardened import J14ClearanceSupervisor
    from j2_clearance_supervisor import J2ClearanceSupervisor
    from j5_j10_v5a_controller import V5AJ5J10Supervisor
    from sumo_traci_runner import run_supervised_sumo

    _ConnTraCIAdapter.TraCIException = traci.TraCIException
    _ConnTraCIAdapter.FatalTraCIError = traci.FatalTraCIError

    run_dir = OUT_ROOT / f"{arm}_{scenario}_seed{seed}"
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics_json = run_dir / "metrics.json"
    if metrics_json.exists():
        return json.loads(metrics_json.read_text(encoding="utf-8"))

    net_file = PROTO_DIR / "smart_district_j2_proto.net.xml"
    bus_routes = INPUTS_DIR / "bus_routes_e4j_p0.rou.xml"
    car_routes = INPUTS_DIR / SCENARIOS[scenario]
    add_files = _write_detectors(run_dir, include_j5_j10=(arm == "adaptive"))

    summary_xml = run_dir / "summary.xml"
    tripinfo_xml = run_dir / "tripinfo.xml"
    collision_xml = run_dir / "collisions.xml"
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
        "--device.rerouting.probability", "0.30",
        "--device.rerouting.period", "60",
        "--device.rerouting.adaptation-steps", "18",
        "--seed", str(seed),
        "--no-step-log", "true",
        "--log", str(log_file),
    ]

    holder: dict = {"j14": None, "j2": None, "j5j10": None}

    def on_step(sim_t: float, conn, _proc) -> None:
        if holder["j14"] is None:
            ad = _ConnTraCIAdapter(conn)
            holder["j14"] = J14ClearanceSupervisor(ad)
            holder["j2"] = J2ClearanceSupervisor(ad)
            if arm == "adaptive":
                holder["j5j10"] = V5AJ5J10Supervisor(ad)
        holder["j14"].step(sim_t)
        holder["j2"].step(sim_t)
        if holder["j5j10"] is not None:
            holder["j5j10"].step(sim_t)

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
            holder["j2"] = None
            holder["j5j10"] = None

    last = sum_root.findall("step")[-1]
    loaded = int(last.get("loaded", "0"))
    inserted = int(last.get("inserted", "0"))
    ended = int(last.get("ended", "0"))
    running = int(last.get("running", "0"))
    waiting = int(last.get("waiting", "0"))
    teleports = int(last.get("teleports", "0"))
    collisions = max(int(last.get("collisions", "0")), len(col_root.findall("collision")))

    car_durs, car_waits, car_speeds = [], [], []
    bus_durs: dict[str, list[float]] = {"B1": [], "B2": [], "B3": []}
    bus_waits: dict[str, list[float]] = {"B1": [], "B2": [], "B3": []}
    bus_reroutes = 0
    for ti in ti_root.findall("tripinfo"):
        dur = float(ti.get("duration", "0"))
        wt = float(ti.get("waitingTime", "0"))
        rlen = float(ti.get("routeLength", "0"))
        if ti.get("vType") == "smart_bus":
            bid = ti.get("id", "")[:2]
            if bid in bus_durs:
                bus_durs[bid].append(dur)
                bus_waits[bid].append(wt)
            if int(ti.get("rerouteNo", "0")) > 0:
                bus_reroutes += 1
        else:
            car_durs.append(dur)
            car_waits.append(wt)
            if dur > 0:
                car_speeds.append(rlen / dur)

    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = [ln for ln in log_lines if "Error:" in ln]
    warnings = [ln for ln in log_lines if "Warning:" in ln]

    for det_out in ("det_j14_out.xml", "det_j2_out.xml", "det_j5_j10_out.xml"):
        (run_dir / det_out).unlink(missing_ok=True)

    out_rec = {
        "arm": arm,
        "scenario": scenario,
        "seed": seed,
        "sim_time_reached": res.sim_time_reached,
        "terminated_verified": res.cleanup.terminated_verified,
        "loaded": loaded,
        "inserted": inserted,
        "ended": ended,
        "running_at_end": running,
        "waiting_at_end": waiting,
        "completion_rate_pct": round(100.0 * ended / max(1, inserted), 2),
        "collisions": collisions,
        "teleports": teleports,
        "bus_reroutes": bus_reroutes,
        "errors": errors,
        "warnings": warnings,
        "car_mean_dur_s": round(sum(car_durs) / max(1, len(car_durs)), 3),
        "car_p95_dur_s": round(_percentile(car_durs, 95), 3),
        "car_mean_wait_s": round(sum(car_waits) / max(1, len(car_waits)), 3),
        "car_mean_speed_mps": round(sum(car_speeds) / max(1, len(car_speeds)), 3),
        "bus_mean_dur_s": {k: round(sum(v) / max(1, len(v)), 2) for k, v in bus_durs.items()},
        "bus_mean_wait_s": {k: round(sum(v) / max(1, len(v)), 2) for k, v in bus_waits.items()},
        "j2_supervisor": holder["j2"].summary(),
        "j14_stats": dict(holder["j14"].stats),
        "j5j10_summary": holder["j5j10"].summary() if holder["j5j10"] is not None else None,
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
            j2s = res["j2_supervisor"]
            j14s = res["j14_stats"]
            j5j10 = res.get("adaptive_summary") or res.get("j5j10_summary") or {}
            skipped_5_10 = (
                (j5j10.get("J5", {}).get("skipped_transitions", 0) + j5j10.get("J10", {}).get("skipped_transitions", 0))
                if j5j10
                else 0
            )
            print(
                f"[{res['arm']:8s}] {res['scenario']} seed={res['seed']:3d} | "
                f"col={res['collisions']} tel={res['teleports']} rer={res['bus_reroutes']} "
                f"end={res['ended']}/{res['inserted']} car={res['car_mean_dur_s']:.1f}s wt={res['car_mean_wait_s']:.1f}s "
                f"j2_holds={j2s['holds_triggered']} j2_uns={j2s['unsafe_releases']} j14_uns={j14s.get('unsafe_release_attempts_blocked', 0)}",
                flush=True,
            )
            if (
                res["collisions"] > 0
                or res["teleports"] > 0
                or res["bus_reroutes"] > 0
                or res["errors"]
                or res["ended"] != res["inserted"]
                or j2s["unsafe_releases"] > 0
                or j2s["skipped_transitions"] > 0
                or skipped_5_10 > 0
            ):
                aborted = True
                abort_reason = (
                    f"{res['arm']} {res['scenario']} seed={res['seed']}: "
                    f"col={res['collisions']} tel={res['teleports']} rer={res['bus_reroutes']} "
                    f"end={res['ended']}/{res['inserted']} j2_uns={j2s['unsafe_releases']} "
                    f"j2_skip={j2s['skipped_transitions']} j510_skip={skipped_5_10}"
                )
                for pending in futs:
                    pending.cancel()
                break

    results.sort(key=lambda r: (r["scenario"], r["seed"], r["arm"]))
    out_json = OUT_ROOT / "v5_b1_6_full_matrix_results.json"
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
