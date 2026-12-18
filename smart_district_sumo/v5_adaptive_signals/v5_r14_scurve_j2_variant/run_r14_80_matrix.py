"""80-run paired validation matrix: J2-Accepted vs J2+R14 S-Curve (S1-S4, seeds 142-151)."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import json
import math
from pathlib import Path
import shutil
import sys
import time
import xml.etree.ElementTree as ET

VAR_DIR = Path(__file__).resolve().parent
V5_ROOT = VAR_DIR.parent
J2_DIR = V5_ROOT / "v5_b1_2_j2_prototype"
HARDENING_DIR = V5_ROOT / "v5_b0_hardening"
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
FULL_VAL_DIR = V5_ROOT / "v5_full_validation"
INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
OUT_ROOT = VAR_DIR / "full_matrix_outputs"
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")

for p in (str(VAR_DIR), str(J2_DIR), str(FULL_VAL_DIR), str(HARDENING_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j14_clearance_supervisor_hardened import J14ClearanceSupervisor  # noqa: E402
from j2_clearance_supervisor import J2ClearanceSupervisor  # noqa: E402
from j5_j10_v5a_controller import V5AJ5J10Supervisor  # noqa: E402
from run_r14_j2_safety_pilot import det_j2_app_r14_bounds  # noqa: E402
from sumo_traci_runner import run_supervised_sumo  # noqa: E402

SCENARIOS = {
    "S1": "routes_S1_low.rou.xml",
    "S2": "routes_S2_normal.rou.xml",
    "S3": "routes_S3_peak.rou.xml",
    "S4": "routes_S4_oversat.rou.xml",
}
SEEDS = tuple(range(142, 152))
R14_LANES = ("R14_J2_J3_0", "R14_J3_J2_0")


class _ConnTraCIAdapter:
    TraCIException = traci.TraCIException
    FatalTraCIError = traci.FatalTraCIError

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


def _write_detectors(run_dir: Path, arm: str) -> list[str]:
    j14_dst = run_dir / "j14_detectors.add.xml"
    j14_dst.write_text(
        (INPUTS_DIR / "j14_detectors.add.xml").read_text(encoding="utf-8").replace("../outputs/det_j14_preview_out.xml", "det_j14_out.xml"),
        encoding="utf-8",
    )
    app_pos, app_end_pos = det_j2_app_r14_bounds(arm)
    j2_dst = run_dir / "j2_detectors.add.xml"
    j2_dst.write_text(
        "<additional>\n"
        f'    <laneAreaDetector id="det_J2_app_R14" lane="R14_J3_J2_0" pos="{app_pos}" endPos="{app_end_pos}" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        '    <laneAreaDetector id="det_J2_exit_R05" lane="R05_J2_J5_0" pos="0.00" endPos="3.00" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        "</additional>\n",
        encoding="utf-8",
    )
    j5_dst = run_dir / "j5_j10_detectors.add.xml"
    j5_dst.write_text((PILOT_DIR / "j5_j10_detectors_template.add.xml").read_text(encoding="utf-8"), encoding="utf-8")
    return [str(j14_dst), str(j2_dst), str(j5_dst)]


def _run_single(task: tuple[str, str, int]) -> dict:
    arm, scenario, seed = task
    run_dir = OUT_ROOT / f"{arm}_{scenario}_seed{seed}"
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics_json = run_dir / "metrics.json"
    if metrics_json.exists():
        return json.loads(metrics_json.read_text(encoding="utf-8"))

    if arm == "j2_accepted":
        net_file = J2_DIR / "smart_district_j2_proto.net.xml"
        stops_file = INPUTS_DIR / "busStops.add.xml"
    else:
        net_file = VAR_DIR / "smart_district_j2_r14_scurve.net.xml"
        stops_file = VAR_DIR / "busStops_j2_r14.add.xml"

    add_files = [str(stops_file)] + _write_detectors(run_dir, arm)
    exp_pos, exp_end_pos = det_j2_app_r14_bounds(arm)
    det_root = ET.parse(run_dir / "j2_detectors.add.xml").getroot()
    app_det = next((d for d in det_root.findall("laneAreaDetector") if d.get("id") == "det_J2_app_R14"), None)
    if app_det is None or app_det.get("pos") != exp_pos or app_det.get("endPos") != exp_end_pos:
        raise AssertionError(f"Detector alignment check failed for {arm}")

    summary_xml = run_dir / "summary.xml"
    tripinfo_xml = run_dir / "tripinfo.xml"
    collision_xml = run_dir / "collisions.xml"
    stopinfo_xml = run_dir / "stopinfo.xml"
    fcd_xml = run_dir / "fcd.xml"
    fcd_gz = run_dir / "fcd.xml.gz"
    log_file = run_dir / "sumo.log"

    cmd = [
        str(SUMO_BIN),
        "--net-file", str(net_file),
        "--route-files", f"{INPUTS_DIR / 'bus_routes_e4j_p0.rou.xml'},{INPUTS_DIR / SCENARIOS[scenario]}",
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
        "--stop-output", str(stopinfo_xml),
        "--fcd-output", str(fcd_xml),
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
            holder["j5j10"] = V5AJ5J10Supervisor(ad)
        holder["j14"].step(sim_t)
        holder["j2"].step(sim_t)
        holder["j5j10"].step(sim_t)

    for attempt in range(2):
        res = run_supervised_sumo(cmd, end_time=7200.0, on_step=on_step)
        try:
            sum_root = ET.parse(summary_xml).getroot()
            col_root = ET.parse(collision_xml).getroot()
            ti_root = ET.parse(tripinfo_xml).getroot()
            si_root = ET.parse(stopinfo_xml).getroot()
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
    bus_reroutes = 0
    for ti in ti_root.findall("tripinfo"):
        dur = float(ti.get("duration", "0"))
        wt = float(ti.get("waitingTime", "0"))
        rlen = float(ti.get("routeLength", "0"))
        if ti.get("vType") == "smart_bus":
            bid = ti.get("id", "")[:2]
            if bid in bus_durs:
                bus_durs[bid].append(dur)
            if int(ti.get("rerouteNo", "0")) > 0:
                bus_reroutes += 1
        else:
            car_durs.append(dur)
            car_waits.append(wt)
            if dur > 0:
                car_speeds.append(rlen / dur)

    bs22_stops = [
        {"veh": st.get("id"), "started": float(st.get("started")), "ended": float(st.get("ended"))}
        for st in si_root.findall("stopinfo")
        if st.get("busStop") == "BS22"
    ]

    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = [ln for ln in log_lines if "Error:" in ln]
    warnings = [ln for ln in log_lines if "Warning:" in ln]

    prev_spd: dict[str, tuple[float, float, str]] = {}
    hb_net, hb_r14 = 0, 0
    for _ev, elem in ET.iterparse(fcd_xml, events=("end",)):
        if elem.tag != "timestep":
            continue
        t_val = float(elem.get("time", "0"))
        for v in elem.findall("vehicle"):
            vid = v.get("id", "")
            spd = float(v.get("speed", "0"))
            lane = v.get("lane", "")
            if vid in prev_spd:
                pt, pspd, plane = prev_spd[vid]
                dt = t_val - pt
                if 0.0 < dt <= 1.5 and (pspd - spd) / dt > 4.505:
                    hb_net += 1
                    if lane in R14_LANES or plane in R14_LANES:
                        hb_r14 += 1
            prev_spd[vid] = (t_val, spd, lane)
        elem.clear()

    # Preserve full raw FCD losslessly as fcd.xml.gz to fit within free disk space
    with open(fcd_xml, "rb") as f_in, gzip.open(fcd_gz, "wb", compresslevel=6) as f_out:
        shutil.copyfileobj(f_in, f_out)
    fcd_xml.unlink()

    for det_out in ("det_j14_out.xml", "det_j2_out.xml", "det_j5_j10_out.xml"):
        (run_dir / det_out).unlink(missing_ok=True)

    rec = {
        "arm": arm,
        "scenario": scenario,
        "seed": seed,
        "det_j2_app_r14": {"pos": exp_pos, "endPos": exp_end_pos},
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
        "bs22_docking_count": len(bs22_stops),
        "bs22_mean_dwell_s": round(sum(s["ended"] - s["started"] for s in bs22_stops) / max(1, len(bs22_stops)), 2),
        "hard_brake_net": hb_net,
        "hard_brake_r14": hb_r14,
        "j2_supervisor": holder["j2"].summary(),
        "j14_stats": dict(holder["j14"].stats),
        "j5j10_summary": holder["j5j10"].summary(),
    }
    metrics_json.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


def main() -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    tasks = [(arm, sc, sd) for sc in ("S1", "S2", "S3", "S4") for sd in SEEDS for arm in ("j2_accepted", "j2_r14_scurve")]
    results = []
    aborted = False
    abort_reason = None

    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_run_single, t): t for t in tasks}
        for fut in as_completed(futs):
            r = fut.result()
            results.append(r)
            j2s = r["j2_supervisor"]
            j14s = r["j14_stats"]
            print(
                f"[{r['arm']:13s}] {r['scenario']} seed={r['seed']} | "
                f"col={r['collisions']} tel={r['teleports']} rer={r['bus_reroutes']} "
                f"end={r['ended']}/{r['inserted']} hb_r14={r['hard_brake_r14']} "
                f"car={r['car_mean_dur_s']:.1f}s j2_uns={j2s['unsafe_releases']} j14_uns={j14s['unsafe_release_attempts_blocked']}",
                flush=True,
            )
            if (
                r["collisions"] > 0
                or r["teleports"] > 0
                or r["bus_reroutes"] > 0
                or r["errors"]
                or r["ended"] != r["inserted"]
                or j2s["unsafe_releases"] > 0
                or j2s["skipped_transitions"] > 0
            ):
                aborted = True
                abort_reason = f"{r['arm']} {r['scenario']} seed={r['seed']}: col={r['collisions']} tel={r['teleports']} end={r['ended']}/{r['inserted']}"
                for pending in futs:
                    pending.cancel()
                break

    results.sort(key=lambda r: (r["scenario"], r["seed"], r["arm"]))
    (OUT_ROOT / "r14_80_matrix_results.json").write_text(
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
