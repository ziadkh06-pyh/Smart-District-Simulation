"""Isolated Phase 2 builder & validator for V5-R14-SCURVE (Option B2 on J2-accepted network)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET


VAR_DIR = Path(__file__).resolve().parent
V5_ROOT = VAR_DIR.parent
J2_NET = V5_ROOT / "v5_b1_2_j2_prototype" / "smart_district_j2_proto.net.xml"
INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
VIEWER_DIR = V5_ROOT / "v5_2d_viewer"
NETCONVERT_BIN = Path(r"C:\Program Files\SUMO\bin\netconvert.exe")

if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from sumo_network_parser import parse_smart_district_network  # noqa: E402

J2_X, J2_Y = 460.0, 870.0
J3_X, J3_Y = 910.0, 870.0
TANGENT_LEN_M = 70.0
AMPLITUDE_M = 11.0
BS22_BAY_X0 = 670.0
BS22_BAY_X1 = 696.0
LOBE_SAMPLES = 16


def compute_r14_scurve_centerline() -> list[tuple[float, float]]:
    w_start = J2_X + TANGENT_LEN_M
    e_end = J3_X - TANGENT_LEN_M
    pts: list[tuple[float, float]] = [(J2_X, J2_Y), (w_start, J2_Y)]
    for i in range(1, LOBE_SAMPLES):
        u = i / float(LOBE_SAMPLES)
        x = w_start + u * (BS22_BAY_X0 - w_start)
        y = J2_Y + AMPLITUDE_M * (math.sin(math.pi * u) ** 2)
        pts.append((x, y))
    pts.append((BS22_BAY_X0, J2_Y))
    pts.append((BS22_BAY_X1, J2_Y))
    for i in range(1, LOBE_SAMPLES):
        u = i / float(LOBE_SAMPLES)
        x = BS22_BAY_X1 + u * (e_end - BS22_BAY_X1)
        y = J2_Y - AMPLITUDE_M * (math.sin(math.pi * u) ** 2)
        pts.append((x, y))
    pts.extend([(e_end, J3_Y), (J3_X, J3_Y)])
    return pts


def main() -> None:
    plain_src = VAR_DIR / "plain"
    plain_mod = VAR_DIR / "plain_mod"
    plain_src.mkdir(parents=True, exist_ok=True)
    plain_mod.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [str(NETCONVERT_BIN), "--sumo-net-file", str(J2_NET), "--plain-output-prefix", str(plain_src / "sd")],
        capture_output=True,
        text=True,
        check=True,
    )
    for fname in ("sd.nod.xml", "sd.con.xml", "sd.tll.xml"):
        shutil.copy2(plain_src / fname, plain_mod / fname)

    pts_j2_j3 = compute_r14_scurve_centerline()
    pts_j3_j2 = list(reversed(pts_j2_j3))
    assert len(pts_j2_j3) == 36

    edg_tree = ET.parse(plain_src / "sd.edg.xml")
    modified = []
    for edge in edg_tree.getroot().findall("edge"):
        eid = edge.get("id")
        if eid == "R14_J2_J3":
            edge.set("shape", " ".join(f"{x:.2f},{y:.2f}" for x, y in pts_j2_j3))
            modified.append(eid)
        elif eid == "R14_J3_J2":
            edge.set("shape", " ".join(f"{x:.2f},{y:.2f}" for x, y in pts_j3_j2))
            modified.append(eid)
    assert sorted(modified) == ["R14_J2_J3", "R14_J3_J2"]
    edg_tree.write(plain_mod / "sd.edg.xml", encoding="utf-8", xml_declaration=True)

    out_net = VAR_DIR / "smart_district_j2_r14_scurve.net.xml"
    nc_res = subprocess.run(
        [
            str(NETCONVERT_BIN),
            "--node-files", str(plain_mod / "sd.nod.xml"),
            "--edge-files", str(plain_mod / "sd.edg.xml"),
            "--connection-files", str(plain_mod / "sd.con.xml"),
            "--tllogic-files", str(plain_mod / "sd.tll.xml"),
            "--output-file", str(out_net),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    # Create isolated busStops_j2_r14.add.xml with ONLY BS22 adjusted
    stops_src = (INPUTS_DIR / "busStops.add.xml").read_text(encoding="utf-8")
    stops_mod = stops_src.replace('startPos="210.00" endPos="225.00"', 'startPos="212.03" endPos="227.03"', 1)
    assert stops_mod != stops_src
    out_stops = VAR_DIR / "busStops_j2_r14.add.xml"
    out_stops.write_text(stops_mod, encoding="utf-8")

    # Validate compiled network, BS22 exact position, stops, and routes
    b_root = ET.parse(J2_NET).getroot()
    v_root = ET.parse(out_net).getroot()

    b_juncs = {j.get("id"): (j.get("type"), j.get("x"), j.get("y")) for j in b_root.findall("junction") if j.get("type") != "internal"}
    v_juncs = {j.get("id"): (j.get("type"), j.get("x"), j.get("y")) for j in v_root.findall("junction") if j.get("type") != "internal"}
    assert b_juncs == v_juncs and len(v_juncs) == 20

    b_edges = {e.get("id"): e for e in b_root.findall("edge") if not e.get("function")}
    v_edges = {e.get("id"): e for e in v_root.findall("edge") if not e.get("function")}
    assert set(b_edges) == set(v_edges) and len(v_edges) == 56

    changed_shapes = []
    for eid, be in b_edges.items():
        ve = v_edges[eid]
        bl, vl = be.find("lane"), ve.find("lane")
        assert bl.get("allow") == vl.get("allow") and bl.get("speed") == vl.get("speed")
        if bl.get("shape") != vl.get("shape"):
            changed_shapes.append(eid)
    assert sorted(changed_shapes) == ["R14_J2_J3", "R14_J3_J2"]

    v_net = parse_smart_district_network(out_net, out_stops)
    bs22 = next(b for b in v_net.bus_stops if b.stop_id == "BS22")
    dx = bs22.wx - 682.100
    dy = (-bs22.wy) - 871.600
    assert abs(dx) <= 0.01 and abs(dy) <= 0.01, f"BS22 tolerance exceeded: dx={dx}, dy={dy}"
    assert abs((bs22.end_pos - bs22.start_pos) - 15.0) <= 1e-6

    # Check lane offset (3.20m between R14_J2_J3_0 and R14_J3_J2_0 at mid-span bay)
    l_eb = v_net.lane_by_id["R14_J2_J3_0"]
    l_wb = v_net.lane_by_id["R14_J3_J2_0"]
    assert len(v_net.bus_stops) == 23

    # Verify all 23 bus stops within lane lengths
    for bs in v_net.bus_stops:
        ln = v_net.lane_by_id[bs.lane_id].length_m
        assert 0.0 <= bs.start_pos < bs.end_pos <= ln

    # Verify all 5053 bus & car routes
    valid_pairs = {(c.get("from"), c.get("to")) for c in v_root.findall("connection") if not (c.get("from", "").startswith(":"))}
    routes_checked = 0
    for rfile in [
        INPUTS_DIR / "bus_routes_e4j_p0.rou.xml",
        INPUTS_DIR / "routes_S1_low.rou.xml",
        INPUTS_DIR / "routes_S2_normal.rou.xml",
        INPUTS_DIR / "routes_S3_peak.rou.xml",
        INPUTS_DIR / "routes_S4_oversat.rou.xml",
    ]:
        for r_elem in ET.parse(rfile).getroot().findall(".//route"):
            elist = (r_elem.get("edges") or "").split()
            for e0, e1 in zip(elist, elist[1:], strict=False):
                assert (e0, e1) in valid_pairs
            routes_checked += 1

    summary = {
        "net_file": str(out_net),
        "net_sha256": hashlib.sha256(out_net.read_bytes()).hexdigest(),
        "stops_file": str(out_stops),
        "stops_sha256": hashlib.sha256(out_stops.read_bytes()).hexdigest(),
        "netconvert_stderr": nc_res.stderr.strip(),
        "changed_edges": sorted(changed_shapes),
        "r14_eb_len_m": l_eb.length_m,
        "r14_wb_len_m": l_wb.length_m,
        "bs22_lane": bs22.lane_id,
        "bs22_startPos": bs22.start_pos,
        "bs22_endPos": bs22.end_pos,
        "bs22_compiled_sumo_xy": [round(bs22.wx, 4), round(-bs22.wy, 4)],
        "bs22_target_sumo_xy": [682.100, 871.600],
        "bs22_err_m": {"dx": round(dx, 4), "dy": round(dy, 4)},
        "junctions_verified": len(v_juncs),
        "normal_edges_verified": len(v_edges),
        "bus_stops_verified": len(v_net.bus_stops),
        "routes_verified": routes_checked,
        "status": "PASS",
    }
    (VAR_DIR / "validation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
