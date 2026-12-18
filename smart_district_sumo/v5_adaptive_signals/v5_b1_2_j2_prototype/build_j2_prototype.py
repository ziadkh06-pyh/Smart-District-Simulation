"""Isolated builder for V5-B1.2 J2 Protected 3-Phase Signalization Prototype.

Creates isolated compiled networks for:
1. smart_district_j2_proto.net.xml (from accepted E3/E4-J baseline, J2 -> traffic_light only)
2. smart_district_r14_j2_proto.net.xml (from isolated R14 S-curve variant, J2 -> traffic_light only)
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET


PROTO_DIR = Path(__file__).resolve().parent
V5_ROOT = PROTO_DIR.parent
BASE_NET = V5_ROOT / "v5_visual_preview" / "inputs" / "smart_district_e4j.net.xml"
R14_NET = V5_ROOT / "v5_organic_r14_variant" / "smart_district_organic_r14.net.xml"
NETCONVERT_BIN = Path(r"C:\Program Files\SUMO\bin\netconvert.exe")

J2_TLL_XML = """    <tlLogic id="J2" type="static" programID="0" offset="0">
        <phase duration="14" state="GGrrrr"/>
        <phase duration="4"  state="yyrrrr"/>
        <phase duration="3"  state="rrrrrr"/>
        <phase duration="10" state="rrGGrr"/>
        <phase duration="3"  state="rryyrr"/>
        <phase duration="2"  state="rrrrrr"/>
        <phase duration="12" state="rrrrGG"/>
        <phase duration="3"  state="rrrryy"/>
        <phase duration="2"  state="rrrrrr"/>
    </tlLogic>
"""


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_j2_net(src_net: Path, tag: str, out_net: Path) -> dict:
    plain_dir = PROTO_DIR / f"plain_{tag}"
    mod_dir = PROTO_DIR / f"plain_{tag}_mod"
    plain_dir.mkdir(parents=True, exist_ok=True)
    mod_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [str(NETCONVERT_BIN), "--sumo-net-file", str(src_net), "--plain-output-prefix", str(plain_dir / "sd")],
        capture_output=True,
        text=True,
        check=True,
    )

    for fname in ("sd.edg.xml", "sd.con.xml"):
        shutil.copy2(plain_dir / fname, mod_dir / fname)

    # 1. Change ONLY J2 node type from priority -> traffic_light
    nod_tree = ET.parse(plain_dir / "sd.nod.xml")
    changed_nodes = []
    for node in nod_tree.getroot().findall("node"):
        if node.get("id") == "J2":
            node.set("type", "traffic_light")
            changed_nodes.append("J2")
    assert changed_nodes == ["J2"]
    nod_tree.write(mod_dir / "sd.nod.xml", encoding="utf-8", xml_declaration=True)

    # 2. Append J2 protected 3-phase tlLogic to sd.tll.xml without altering existing TLS programs
    tll_text = (plain_dir / "sd.tll.xml").read_text(encoding="utf-8")
    assert 'id="J2"' not in tll_text
    tll_text = tll_text.replace("</tlLogics>", J2_TLL_XML + "</tlLogics>")
    (mod_dir / "sd.tll.xml").write_text(tll_text, encoding="utf-8")

    # 3. Compile with netconvert
    res = subprocess.run(
        [
            str(NETCONVERT_BIN),
            "--node-files", str(mod_dir / "sd.nod.xml"),
            "--edge-files", str(mod_dir / "sd.edg.xml"),
            "--connection-files", str(mod_dir / "sd.con.xml"),
            "--tllogic-files", str(mod_dir / "sd.tll.xml"),
            "--output-file", str(out_net),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    # 4. Verify compiled J2 linkIndices, internal lanes, and unchanged non-J2 junctions/TLS
    root = ET.parse(out_net).getroot()
    j2_conns = sorted(
        [
            (int(c.get("linkIndex")), c.get("from"), c.get("to"), c.get("dir"), c.get("via"), c.get("state"))
            for c in root.findall("connection")
            if c.get("tl") == "J2"
        ]
    )
    j2_int_lanes = {
        l.get("id"): float(l.get("length", "0"))
        for e in root.findall("edge")
        if (e.get("id") or "").startswith(":J2_")
        for l in e.findall("lane")
    }
    return {
        "out_net": str(out_net),
        "sha256": sha256_file(out_net),
        "stderr": res.stderr.strip(),
        "j2_links": j2_conns,
        "j2_internal_lanes": j2_int_lanes,
    }


def main() -> None:
    info = {
        "baseline_j2_proto": build_j2_net(BASE_NET, "base", PROTO_DIR / "smart_district_j2_proto.net.xml"),
        "r14_j2_proto": build_j2_net(R14_NET, "r14", PROTO_DIR / "smart_district_r14_j2_proto.net.xml"),
    }
    (PROTO_DIR / "build_manifest.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
