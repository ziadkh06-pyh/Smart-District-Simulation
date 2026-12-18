"""Phase 3 Safety Pilot (8 runs): J2-Accepted vs J2+R14 S-Curve on S1 & S4 (seeds 42, 909)."""

from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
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
OUT_ROOT = VAR_DIR / "post_alignment_pilot_outputs"
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")

for p in (str(J2_DIR), str(FULL_VAL_DIR), str(HARDENING_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j14_clearance_supervisor_hardened import J14ClearanceSupervisor  # noqa: E402
from j2_clearance_supervisor import J2ClearanceSupervisor  # noqa: E402
from j5_j10_v5a_controller import V5AJ5J10Supervisor  # noqa: E402
from sumo_traci_runner import run_supervised_sumo  # noqa: E402

SCENARIOS = {"S1": "routes_S1_low.rou.xml", "S4": "routes_S4_oversat.rou.xml"}
SEEDS = (42, 909)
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


def det_j2_app_r14_bounds(arm: str) -> tuple[str, str]:
    if arm == "j2_r14_scurve":
        return ("391.51", "436.51")
    if arm == "j2_accepted":
        return ("387.40", "432.40")
    raise ValueError(f"Unknown arm: {arm}")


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


def run_one(arm: str, scenario: str, seed: int) -> dict:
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
        raise AssertionError(f"Detector alignment check failed for {arm}: got {app_det.attrib if app_det is not None else None}")
    summary_xml = run_dir / "summary.xml"
    tripinfo_xml = run_dir / "tripinfo.xml"
    collision_xml = run_dir / "collisions.xml"
    stopinfo_xml = run_dir / "stopinfo.xml"
    fcd_xml = run_dir / "fcd.xml"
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
    inserted = int(last.get("inserted", "0"))
    ended = int(last.get("ended", "0"))
    teleports = int(last.get("teleports", "0"))
    collisions = max(int(last.get("collisions", "0")), len(col_root.findall("collision")))

    car_durs, car_waits = [], []
    bus_durs = {"B1": [], "B2": [], "B3": []}
    bus_reroutes = 0
    for ti in ti_root.findall("tripinfo"):
        dur, wt = float(ti.get("duration", "0")), float(ti.get("waitingTime", "0"))
        if ti.get("vType") == "smart_bus":
            bus_durs[ti.get("id", "")[:2]].append(dur)
            if int(ti.get("rerouteNo", "0")) > 0:
                bus_reroutes += 1
        else:
            car_durs.append(dur)
            car_waits.append(wt)

    bs22_stops = [
        {"veh": st.get("id"), "started": float(st.get("started")), "ended": float(st.get("ended"))}
        for st in si_root.findall("stopinfo")
        if st.get("busStop") == "BS22"
    ]

    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = [ln for ln in log_lines if "Error:" in ln]
    warnings = [ln for ln in log_lines if "Warning:" in ln]

    # Parse FCD for R14 hard braking and min speed on R14 curves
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

    # Delete large fcd.xml only if clean and not seed=42 S4; actually keep all logs/JSONs/XMLs except oversized FCDs?
    # Keep raw outputs as requested; 8 runs * ~15MB FCD = ~120MB fits easily in free space.
    for det_out in ("det_j14_out.xml", "det_j2_out.xml", "det_j5_j10_out.xml"):
        (run_dir / det_out).unlink(missing_ok=True)

    rec = {
        "arm": arm,
        "scenario": scenario,
        "seed": seed,
        "det_j2_app_r14": {"pos": exp_pos, "endPos": exp_end_pos},
        "terminated_verified": res.cleanup.terminated_verified,
        "inserted": inserted,
        "ended": ended,
        "collisions": collisions,
        "teleports": teleports,
        "bus_reroutes": bus_reroutes,
        "errors": errors,
        "warnings": warnings,
        "car_mean_dur_s": round(sum(car_durs) / max(1, len(car_durs)), 2),
        "car_p95_dur_s": round(_percentile(car_durs, 95), 2),
        "car_mean_wait_s": round(sum(car_waits) / max(1, len(car_waits)), 2),
        "bus_mean_dur_s": {k: round(sum(v) / max(1, len(v)), 2) for k, v in bus_durs.items()},
        "bs22_docking_count": len(bs22_stops),
        "bs22_mean_dwell_s": round(sum(s["ended"] - s["started"] for s in bs22_stops) / max(1, len(bs22_stops)), 2),
        "hard_brake_net": hb_net,
        "hard_brake_r14": hb_r14,
        "j2_supervisor": holder["j2"].summary(),
        "j14_stats": dict(holder["j14"].stats),
    }
    (run_dir / "metrics.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return rec


def main() -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    results = []
    aborted = False
    for sc in ("S1", "S4"):
        for sd in SEEDS:
            for arm in ("j2_accepted", "j2_r14_scurve"):
                r = run_one(arm, sc, sd)
                results.append(r)
                j2s = r["j2_supervisor"]
                print(
                    f"[{arm:13s}] {sc} seed={sd:3d} | col={r['collisions']} tel={r['teleports']} "
                    f"rer={r['bus_reroutes']} end={r['ended']}/{r['inserted']} bs22={r['bs22_docking_count']} "
                    f"car={r['car_mean_dur_s']:.2f}s wt={r['car_mean_wait_s']:.2f}s "
                    f"hb_r14={r['hard_brake_r14']} j2_min_r={j2s['min_rear_at_release_m']}m",
                    flush=True,
                )
                if (
                    r["collisions"] > 0
                    or r["teleports"] > 0
                    or r["bus_reroutes"] > 0
                    or r["ended"] != r["inserted"]
                    or j2s["unsafe_releases"] > 0
                    or r["errors"]
                ):
                    aborted = True
                    break
            if aborted:
                break
        if aborted:
            break

    (OUT_ROOT / "r14_safety_pilot_results.json").write_text(
        json.dumps({"aborted": aborted, "elapsed_s": round(time.perf_counter() - t0, 2), "runs": results}, indent=2),
        encoding="utf-8",
    )
    print(f"Done in {time.perf_counter() - t0:.1f}s | aborted={aborted}", flush=True)


if __name__ == "__main__":
    main()
