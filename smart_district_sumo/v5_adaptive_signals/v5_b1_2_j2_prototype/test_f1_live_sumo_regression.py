"""Isolated live SUMO regression test for J2 F1 stale-commitment pruning (P1/B3 & P3/B2)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


PROTO_DIR = Path(__file__).resolve().parent
V5_ROOT = PROTO_DIR.parent
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
OUT_DIR = PROTO_DIR / "f1_live_regression"
SUMO_BIN = Path(r"C:\Program Files\SUMO\bin\sumo.exe")

for p in (str(PROTO_DIR), str(PILOT_DIR), r"C:\Program Files\SUMO\tools"):
    if p not in sys.path:
        sys.path.insert(0, p)

import traci  # noqa: E402
from j2_clearance_supervisor import J2ClearanceSupervisor  # noqa: E402
from sumo_traci_runner import run_supervised_sumo  # noqa: E402


class _ConnTraCIAdapter:
    TraCIException = traci.TraCIException
    FatalTraCIError = traci.FatalTraCIError

    def __init__(self, conn):
        self.trafficlight = conn.trafficlight
        self.lane = conn.lane
        self.vehicle = conn.vehicle
        self.lanearea = conn.lanearea


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    net_file = PROTO_DIR / "smart_district_j2_proto.net.xml"

    # Deterministic 2-bus route file:
    # - B3_F1 (P1): departs t=0 on R14_J3_J2 inside det_J2_app_R14, clears R05_J2_J5, arrives/exits at pos=45m before P1 All-Red (t=18s)
    # - B2_F1 (P3): departs t=36 on R13_J1_J2 inside P3 45m approach zone, clears R05_J2_J5, arrives/exits at pos=45m before P3 All-Red (t=51s)
    rou_xml = OUT_DIR / "f1_regression.rou.xml"
    rou_xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<routes>\n"
        '    <vType id="smart_bus" vClass="bus" length="12.0" width="2.55" minGap="2.5" accel="1.2" decel="3.5" maxSpeed="13.89" sigma="0.0"/>\n'
        '    <vehicle id="B3_F1" type="smart_bus" depart="0.00" departPos="390.00" departSpeed="11.11" arrivalPos="45.00">\n'
        '        <route edges="R14_J3_J2 R05_J2_J5"/>\n'
        "    </vehicle>\n"
        '    <vehicle id="B2_F1" type="smart_bus" depart="36.00" departPos="295.00" departSpeed="11.11" arrivalPos="45.00">\n'
        '        <route edges="R13_J1_J2 R05_J2_J5"/>\n'
        "    </vehicle>\n"
        "</routes>\n",
        encoding="utf-8",
    )

    det_xml = OUT_DIR / "j2_detectors.add.xml"
    det_xml.write_text(
        "<additional>\n"
        '    <laneAreaDetector id="det_J2_app_R14" lane="R14_J3_J2_0" pos="387.40" endPos="432.40" vTypes="smart_bus" period="1.0" file="det_j2_f1_out.xml"/>\n'
        '    <laneAreaDetector id="det_J2_exit_R05" lane="R05_J2_J5_0" pos="0.00" endPos="3.00" vTypes="smart_bus" period="1.0" file="det_j2_f1_out.xml"/>\n'
        "</additional>\n",
        encoding="utf-8",
    )

    summary_xml = OUT_DIR / "summary.xml"
    tripinfo_xml = OUT_DIR / "tripinfo.xml"
    collision_xml = OUT_DIR / "collisions.xml"
    log_file = OUT_DIR / "sumo.log"

    cmd = [
        str(SUMO_BIN),
        "--net-file", str(net_file),
        "--route-files", str(rou_xml),
        "--additional-files", str(det_xml),
        "--begin", "0",
        "--end", "70",
        "--step-length", "1.0",
        "--collision.action", "warn",
        "--collision.check-junctions", "true",
        "--collision-output", str(collision_xml),
        "--summary-output", str(summary_xml),
        "--tripinfo-output", str(tripinfo_xml),
        "--no-step-log", "true",
        "--log", str(log_file),
    ]

    holder: dict = {"sup": None}
    trace: list[dict] = []
    milestones: dict[str, dict] = {"B3_F1": {}, "B2_F1": {}}
    prev_p1: set[str] = set()
    prev_p3: set[str] = set()
    prune_counts = {"B3_F1": 0, "B2_F1": 0}
    conflicting_states = 0

    def on_step(sim_t: float, conn, _proc) -> None:
        nonlocal prev_p1, prev_p3, conflicting_states
        if holder["sup"] is None:
            holder["sup"] = J2ClearanceSupervisor(_ConnTraCIAdapter(conn))
        sup: J2ClearanceSupervisor = holder["sup"]

        # Capture pre-step vehicle presence & positions
        active_ids = set(conn.vehicle.getIDList())
        veh_snap = {}
        for bid in ("B3_F1", "B2_F1"):
            if bid in active_ids:
                ln = str(conn.vehicle.getLaneID(bid))
                pos = round(float(conn.vehicle.getLanePosition(bid)), 2)
                vlen = round(float(conn.vehicle.getLength(bid)), 2)
                veh_snap[bid] = {"lane": ln, "pos": pos, "rear": round(pos - vlen, 2)}

        ret = sup.step(sim_t)
        ph = int(conn.trafficlight.getPhase("J2"))
        ryg = str(conn.trafficlight.getRedYellowGreenState("J2"))

        # Verify no conflicting green/yellow across P1(0,1), P2(2,3), P3(4,5)
        groups_active = sum(
            1 for grp in ((0, 1), (2, 3), (4, 5)) if any(ryg[i] in ("G", "g", "y", "Y") for i in grp)
        )
        if groups_active > 1:
            conflicting_states += 1

        cur_p1 = set(sup.committed_p1)
        cur_p3 = set(sup.committed_p3)

        # Track commit, positive clearance, prune, departure, and All-Red events
        if "B3_F1" in cur_p1 and "B3_F1" not in prev_p1:
            milestones["B3_F1"]["committed_t"] = sim_t
            milestones["B3_F1"]["committed_phase"] = ph
        if "B3_F1" in prev_p1 and "B3_F1" not in cur_p1:
            prune_counts["B3_F1"] += 1
            milestones["B3_F1"]["pruned_t"] = sim_t
            milestones["B3_F1"]["pruned_phase"] = ph
            milestones["B3_F1"]["pruned_veh_snap"] = veh_snap.get("B3_F1")
        if "B3_F1" not in active_ids and "committed_t" in milestones["B3_F1"] and "departed_exit_t" not in milestones["B3_F1"]:
            milestones["B3_F1"]["departed_exit_t"] = sim_t
            milestones["B3_F1"]["departed_phase"] = ph
        if ph == 2 and "allred_start_t" not in milestones["B3_F1"]:
            milestones["B3_F1"]["allred_start_t"] = sim_t
            milestones["B3_F1"]["allred_active_ids"] = sorted(active_ids)
        if ret == "RELEASED_P2" and "released_t" not in milestones["B3_F1"]:
            milestones["B3_F1"]["released_t"] = sim_t

        if "B2_F1" in cur_p3 and "B2_F1" not in prev_p3:
            milestones["B2_F1"]["committed_t"] = sim_t
            milestones["B2_F1"]["committed_phase"] = ph
        if "B2_F1" in prev_p3 and "B2_F1" not in cur_p3:
            prune_counts["B2_F1"] += 1
            milestones["B2_F1"]["pruned_t"] = sim_t
            milestones["B2_F1"]["pruned_phase"] = ph
            milestones["B2_F1"]["pruned_veh_snap"] = veh_snap.get("B2_F1")
        if "B2_F1" not in active_ids and "committed_t" in milestones["B2_F1"] and "departed_exit_t" not in milestones["B2_F1"]:
            milestones["B2_F1"]["departed_exit_t"] = sim_t
            milestones["B2_F1"]["departed_phase"] = ph
        if ph == 8 and "allred_start_t" not in milestones["B2_F1"]:
            milestones["B2_F1"]["allred_start_t"] = sim_t
            milestones["B2_F1"]["allred_active_ids"] = sorted(active_ids)
        if ret == "RELEASED_P1" and "released_t" not in milestones["B2_F1"]:
            milestones["B2_F1"]["released_t"] = sim_t

        prev_p1, prev_p3 = cur_p1, cur_p3
        trace.append(
            {
                "t": sim_t,
                "phase": ph,
                "ryg": ryg,
                "ret": ret,
                "fsm": sup.fsm_state,
                "committed_p1": sorted(cur_p1),
                "committed_p3": sorted(cur_p3),
                "vehs": veh_snap,
            }
        )

    res = run_supervised_sumo(cmd, end_time=70.0, on_step=on_step)
    sup: J2ClearanceSupervisor = holder["sup"]
    sup_sum = sup.summary()

    last_step = ET.parse(summary_xml).getroot().findall("step")[-1]
    inserted = int(last_step.get("inserted", "0"))
    ended = int(last_step.get("ended", "0"))
    teleports = int(last_step.get("teleports", "0"))
    collisions = max(int(last_step.get("collisions", "0")), len(ET.parse(collision_xml).getroot().findall("collision")))
    log_text = log_file.read_text(encoding="utf-8", errors="replace")
    log_issues = [l for l in log_text.splitlines() if "Warning:" in l or "Error:" in l]

    # Required assertions
    assert res.cleanup.terminated_verified, "SUMO cleanup not verified"
    assert collisions == 0 and teleports == 0 and inserted == 2 and ended == 2, "Trip/safety failure"
    assert conflicting_states == 0 and sup_sum["skipped_transitions"] == 0, "Signal safety failure"
    assert sup_sum["sensor_fault_holds"] == 0, f"False S4_SENSOR_FAULT_HOLD: {sup_sum}"
    assert sup_sum["stall_safe_holds"] == 0 and sup_sum["traci_command_faults"] == 0 and sup_sum["traci_verify_faults"] == 0
    assert sup_sum["unsafe_releases"] == 0

    for bid, expected_pruned_phases in (("B3_F1", (0, 1)), ("B2_F1", (6, 7))):
        m = milestones[bid]
        assert prune_counts[bid] == 1, f"{bid} prune count={prune_counts[bid]}"
        assert m["pruned_phase"] in expected_pruned_phases, f"{bid} not pruned in green/yellow: {m}"
        assert m["pruned_veh_snap"]["lane"] == "R05_J2_J5_0" and m["pruned_veh_snap"]["rear"] >= 3.0, f"{bid} lacked positive clearance: {m}"
        assert m["departed_exit_t"] < m["allred_start_t"], f"{bid} did not leave exit lane before All-Red: {m}"
        assert bid not in m["allred_active_ids"], f"{bid} still present in All-Red: {m}"
        assert "released_t" in m, f"{bid} All-Red did not release cleanly: {m}"

    result = {
        "verdict": "PASS",
        "cleanup": {
            "pid": res.cleanup.pid,
            "returncode": res.cleanup.returncode,
            "terminated_verified": res.cleanup.terminated_verified,
        },
        "safety": {
            "inserted": inserted,
            "ended": ended,
            "collisions": collisions,
            "teleports": teleports,
            "conflicting_states": conflicting_states,
            "log_issues": log_issues,
        },
        "prune_counts": prune_counts,
        "milestones": milestones,
        "j2_supervisor_summary": sup_sum,
    }
    (OUT_DIR / "f1_live_trace.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")
    (OUT_DIR / "f1_live_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
