"""Phase C targeted validation for V5-B1.2 J2 Protected Signalization Prototype."""

from __future__ import annotations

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
R14_DIR = V5_ROOT / "v5_organic_r14_variant"
OUT_ROOT = PROTO_DIR / "targeted_outputs"
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")

for p in (str(PROTO_DIR), str(FULL_VAL_DIR), str(HARDENING_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j14_clearance_supervisor_hardened import J14ClearanceSupervisor  # noqa: E402
from j2_clearance_supervisor import J2ClearanceSupervisor  # noqa: E402
from j5_j10_v5a_controller import V5AJ5J10Supervisor  # noqa: E402
from sumo_traci_runner import run_supervised_sumo  # noqa: E402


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


def _write_j2_detectors(run_dir: Path, r14_len: float) -> Path:
    app_start = round(r14_len - 45.0, 2)
    xml = (
        "<additional>\n"
        f'    <laneAreaDetector id="det_J2_app_R14" lane="R14_J3_J2_0" pos="{app_start:.2f}" endPos="{r14_len:.2f}" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        '    <laneAreaDetector id="det_J2_exit_R05" lane="R05_J2_J5_0" pos="0.00" endPos="3.00" vTypes="smart_bus" period="1.0" file="det_j2_out.xml"/>\n'
        "</additional>\n"
    )
    p = run_dir / "j2_detectors.add.xml"
    p.write_text(xml, encoding="utf-8")
    return p


def run_case(
    name: str,
    *,
    net_file: Path,
    stops_file: Path,
    car_routes: Path,
    seed: int,
    adaptive_j5_j10: bool,
    r14_len: float,
) -> dict:
    run_dir = OUT_ROOT / name
    run_dir.mkdir(parents=True, exist_ok=True)

    j14_det_dst = run_dir / "j14_detectors.add.xml"
    j14_det_dst.write_text(
        (INPUTS_DIR / "j14_detectors.add.xml").read_text(encoding="utf-8").replace("../outputs/det_j14_preview_out.xml", "det_j14_out.xml"),
        encoding="utf-8",
    )
    j2_det_dst = _write_j2_detectors(run_dir, r14_len)
    add_files = [str(stops_file), str(j14_det_dst), str(j2_det_dst)]
    if adaptive_j5_j10:
        j5_det_dst = run_dir / "j5_j10_detectors.add.xml"
        j5_det_dst.write_text((PILOT_DIR / "j5_j10_detectors_template.add.xml").read_text(encoding="utf-8"), encoding="utf-8")
        add_files.append(str(j5_det_dst))

    summary_xml = run_dir / "summary.xml"
    tripinfo_xml = run_dir / "tripinfo.xml"
    collision_xml = run_dir / "collisions.xml"
    log_file = run_dir / "sumo.log"

    cmd = [
        str(SUMO_BIN),
        "--net-file", str(net_file),
        "--route-files", f"{INPUTS_DIR / 'bus_routes_e4j_p0.rou.xml'},{car_routes}",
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
            if adaptive_j5_j10:
                holder["j5j10"] = V5AJ5J10Supervisor(ad)
        holder["j14"].step(sim_t)
        holder["j2"].step(sim_t)
        if holder["j5j10"] is not None:
            holder["j5j10"].step(sim_t)

    res = run_supervised_sumo(cmd, end_time=7200.0, on_step=on_step)

    sum_root = ET.parse(summary_xml).getroot()
    last = sum_root.findall("step")[-1]
    inserted = int(last.get("inserted", "0"))
    ended = int(last.get("ended", "0"))
    teleports = int(last.get("teleports", "0"))
    collisions = max(int(last.get("collisions", "0")), len(ET.parse(collision_xml).getroot().findall("collision")))

    car_durs, car_waits = [], []
    bus_durs = {"B1": [], "B2": [], "B3": []}
    bus_reroutes = 0
    for ti in ET.parse(tripinfo_xml).getroot().findall("tripinfo"):
        dur, wt = float(ti.get("duration", "0")), float(ti.get("waitingTime", "0"))
        if ti.get("vType") == "smart_bus":
            bus_durs[ti.get("id", "")[:2]].append(dur)
            if int(ti.get("rerouteNo", "0")) > 0:
                bus_reroutes += 1
        else:
            car_durs.append(dur)
            car_waits.append(wt)

    log_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = [ln for ln in log_lines if "Error:" in ln]
    warnings = [ln for ln in log_lines if "Warning:" in ln]

    for det_out in ("det_j14_out.xml", "det_j2_out.xml", "det_j5_j10_out.xml"):
        (run_dir / det_out).unlink(missing_ok=True)

    return {
        "case": name,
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
        "j2_supervisor": holder["j2"].summary(),
        "j14_stats": dict(holder["j14"].stats),
        "j5j10_summary": holder["j5j10"].summary() if holder["j5j10"] is not None else None,
    }


def main() -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    results = [
        run_case(
            "baseline_S1_seed909_j2proto",
            net_file=PROTO_DIR / "smart_district_j2_proto.net.xml",
            stops_file=INPUTS_DIR / "busStops.add.xml",
            car_routes=INPUTS_DIR / "routes_S1_low.rou.xml",
            seed=909,
            adaptive_j5_j10=False,
            r14_len=432.40,
        ),
        run_case(
            "adaptive_S1_seed909_j2proto",
            net_file=PROTO_DIR / "smart_district_j2_proto.net.xml",
            stops_file=INPUTS_DIR / "busStops.add.xml",
            car_routes=INPUTS_DIR / "routes_S1_low.rou.xml",
            seed=909,
            adaptive_j5_j10=True,
            r14_len=432.40,
        ),
        run_case(
            "r14_S4_seed101_j2proto",
            net_file=PROTO_DIR / "smart_district_r14_j2_proto.net.xml",
            stops_file=R14_DIR / "busStops_r14.add.xml",
            car_routes=INPUTS_DIR / "routes_S4_oversat.rou.xml",
            seed=101,
            adaptive_j5_j10=False,
            r14_len=436.51,
        ),
    ]
    out_json = OUT_ROOT / "j2_targeted_validation_results.json"
    out_json.write_text(json.dumps({"elapsed_s": round(time.perf_counter() - t0, 2), "cases": results}, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
