"""Read-only reconciliation script for V5-B1.6 80-run matrix outputs."""

import json
import sys
from pathlib import Path

PROTO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROTO_DIR.parents[1] / "v4_3_16_j14_hybrid_e4j"))
import verify_e4j_artifacts as v  # noqa: E402

print("PROTECTED_POST:", v.verify_protected_hashes())

p = PROTO_DIR / "full_matrix_outputs" / "v5_b1_6_full_matrix_results.json"
data = json.loads(p.read_text(encoding="utf-8"))
runs = data["runs"]
print("Total runs:", len(runs), "aborted:", data["aborted"], "all_terminated:", all(r["terminated_verified"] for r in runs))
print(
    "Total col:", sum(r["collisions"] for r in runs),
    "tel:", sum(r["teleports"] for r in runs),
    "reroutes:", sum(r["bus_reroutes"] for r in runs),
    "errors:", sum(len(r["errors"]) for r in runs),
    "warnings:", sum(len(r["warnings"]) for r in runs),
    "incomplete:", sum(1 for r in runs if r["ended"] != r["inserted"]),
)

for r in runs:
    if r["warnings"]:
        print("WARN:", r["arm"], r["scenario"], r["seed"], r["warnings"])

for sc in ("S1", "S2", "S3", "S4"):
    b = [r for r in runs if r["scenario"] == sc and r["arm"] == "baseline"]
    a = [r for r in runs if r["scenario"] == sc and r["arm"] == "adaptive"]
    assert len(b) == 10 and len(a) == 10
    print(f"\n=== {sc} (10 pairs) ===")
    for lbl, k, unit in [
        ("Car Mean Dur", "car_mean_dur_s", "s"),
        ("Car P95 Dur", "car_p95_dur_s", "s"),
        ("Car Mean Wait", "car_mean_wait_s", "s"),
        ("Car Mean Spd", "car_mean_speed_mps", "m/s"),
    ]:
        bv = sum(x[k] for x in b) / 10.0
        av = sum(x[k] for x in a) / 10.0
        print(f"  {lbl:14s}: {bv:.2f} -> {av:.2f} {unit} ({100*(av-bv)/bv:+.2f}%)")
    for bid in ("B1", "B2", "B3"):
        bd = sum(x["bus_mean_dur_s"][bid] for x in b) / 10.0
        ad = sum(x["bus_mean_dur_s"][bid] for x in a) / 10.0
        bw = sum(x["bus_mean_wait_s"][bid] for x in b) / 10.0
        aw = sum(x["bus_mean_wait_s"][bid] for x in a) / 10.0
        print(f"  Bus {bid} Dur/Wt: {bd:.1f}/{bw:.1f} -> {ad:.1f}/{aw:.1f} s ({100*(ad-bd)/bd:+.2f}% dur)")
    j2_holds = sum(x["j2_supervisor"]["holds_triggered"] for x in a + b)
    j2_uns = sum(x["j2_supervisor"]["unsafe_releases"] for x in a + b)
    j2_flt = sum(
        x["j2_supervisor"]["sensor_fault_holds"]
        + x["j2_supervisor"]["stall_safe_holds"]
        + x["j2_supervisor"]["traci_read_faults"]
        + x["j2_supervisor"]["traci_command_faults"]
        + x["j2_supervisor"]["traci_verify_faults"]
        for x in a + b
    )
    j14_holds = sum(x["j14_stats"].get("holds_triggered", 0) for x in a + b)
    j14_uns = sum(x["j14_stats"].get("unsafe_release_attempts_blocked", 0) for x in a + b)
    j2_min_r = min(x["j2_supervisor"]["min_rear_at_release_m"] for x in a + b if x["j2_supervisor"]["min_rear_at_release_m"] is not None)
    max_w5 = max(x["j5j10_summary"]["J5"]["max_wait_s"] for x in a)
    max_w10 = max(x["j5j10_summary"]["J10"]["max_wait_s"] for x in a)
    bext = sum(x["j5j10_summary"]["J5"]["decisions"]["BUS_EXT_GRANTS"] + x["j5j10_summary"]["J10"]["decisions"]["BUS_EXT_GRANTS"] for x in a)
    spil = sum(x["j5j10_summary"]["J5"]["decisions"]["SPILLBACK"] + x["j5j10_summary"]["J10"]["decisions"]["SPILLBACK"] for x in a)
    ovd = sum(x["j5j10_summary"]["J5"]["decisions"]["OVERDUE"] + x["j5j10_summary"]["J10"]["decisions"]["OVERDUE"] for x in a)
    fb = sum(x["j5j10_summary"]["J5"]["decisions"]["FALLBACKS"] + x["j5j10_summary"]["J10"]["decisions"]["FALLBACKS"] for x in a)
    print(f"  Supervisors   : J2_holds={j2_holds} uns={j2_uns} flt={j2_flt} min_rear={j2_min_r:.2f}m | J14_holds={j14_holds} blk={j14_uns} | J5/J10 max_wait={max_w5}/{max_w10}s | bus_ext={bext} spill={spil} ovd={ovd} fb={fb}")
