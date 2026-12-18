"""P2.5.29 continuous passenger demand: cutoffs, determinism, validation.

Generator-level tests against static XML data only (tmp_path outputs);
no SUMO/TraCI launch, no production database contact.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_DIR = Path(__file__).resolve().parents[1]
VIEWER_DIR = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from network_profiles import DEFAULT_PROFILE_ID, get_network_profile  # noqa: E402
from sumo_passenger_demand import (  # noqa: E402
    ContinuousDemandConfig,
    generate_continuous_passenger_route_xml,
)

PROFILE = get_network_profile(DEFAULT_PROFILE_ID)
SIM_END = 7200


def _generate(tmp_path, config, name="demand.rou.xml"):
    return generate_continuous_passenger_route_xml(
        PROFILE,
        output_path=tmp_path / name,
        config=config,
        simulation_end_s=SIM_END,
        scenario="S3",
    )


def _persons(path: Path):
    import xml.etree.ElementTree as ET

    root = ET.parse(path).getroot()
    return root.findall("person")


def test_deterministic_bytes_and_unique_ids(tmp_path):
    cfg = ContinuousDemandConfig()
    p1, m1 = _generate(tmp_path, cfg, "a.rou.xml")
    p2, m2 = _generate(tmp_path, cfg, "b.rou.xml")
    assert p1.read_bytes() == p2.read_bytes()
    assert m1["total_passengers"] == m2["total_passengers"] > 0
    ids = [p.attrib["id"] for p in _persons(p1)]
    assert len(ids) == len(set(ids)) == m1["total_passengers"]
    assert m1["mode"] == "continuous_v1"
    assert m1["excluded_origins"] == []


def test_no_departures_after_old_cutoff_and_per_stop_cutoffs_respected(tmp_path):
    cfg = ContinuousDemandConfig()  # defaults: B=120 buffer, window to sim end
    path, meta = _generate(tmp_path, cfg)
    persons = _persons(path)
    assert persons
    # Continuity past the legacy 743 s final-batch cutoff.
    assert max(float(p.attrib["depart"]) for p in persons) > 743.0
    # Every departure respects its origin stop's t_safe (0.01 rounding tolerance).
    t_safe = {(o["line"], o["stop"]): o["t_safe_s"] for o in meta["origins"]}
    origin_of = {}
    xml_lines = path.read_text(encoding="utf-8").splitlines()
    # Origin stop is the walk element's busStop following each person element.
    import xml.etree.ElementTree as ET

    for person in ET.parse(path).getroot().findall("person"):
        walk = person.find("walk")
        origin_of[person.attrib["id"]] = (walk.attrib.get("busStop") if walk is not None else None)
    for p in persons:
        line = p.attrib["id"].split("_")[1]
        origin = origin_of[p.attrib["id"]]
        assert float(p.attrib["depart"]) <= t_safe[(line, origin)] + 0.011


def test_demand_end_is_hard_boundary(tmp_path):
    cfg = ContinuousDemandConfig(demand_end_s=600.0)
    path, meta = _generate(tmp_path, cfg)
    persons = _persons(path)
    assert persons
    assert max(float(p.attrib["depart"]) for p in persons) <= 600.0
    assert meta["demand_end_s"] == 600.0


def test_line_stream_independence(tmp_path):
    base = ContinuousDemandConfig()
    altered = ContinuousDemandConfig(rates_per_min={"B1": 5.0, "B2": 2.0, "B3": 1.0})
    p_base, _ = _generate(tmp_path, base, "base.rou.xml")
    p_alt, _ = _generate(tmp_path, altered, "alt.rou.xml")

    def departures_by_line(path):
        out = {"B1": [], "B2": [], "B3": []}
        for p in _persons(path):
            out[p.attrib["id"].split("_")[1]].append(float(p.attrib["depart"]))
        return out

    base_dep = departures_by_line(p_base)
    alt_dep = departures_by_line(p_alt)
    assert alt_dep["B2"] == base_dep["B2"]
    assert alt_dep["B3"] == base_dep["B3"]
    assert len(alt_dep["B1"]) != len(base_dep["B1"])


def test_seed_changes_schedule_andvalidation_rejects_bad_config(tmp_path):
    cfg_a = ContinuousDemandConfig(seed=42)
    cfg_b = ContinuousDemandConfig(seed=43)
    pa, _ = _generate(tmp_path, cfg_a, "seed42.rou.xml")
    pb, _ = _generate(tmp_path, cfg_b, "seed43.rou.xml")
    assert pa.read_bytes() != pb.read_bytes()

    with pytest.raises(ValueError):
        _generate(tmp_path, ContinuousDemandConfig(seed=-1), "bad1.rou.xml")
    with pytest.raises(ValueError):
        _generate(tmp_path, ContinuousDemandConfig(seed=2_147_483_648), "bad2.rou.xml")
    with pytest.raises(ValueError):
        _generate(
            tmp_path,
            ContinuousDemandConfig(rates_per_min={"B1": 21.0, "B2": 0.0, "B3": 0.0}),
            "bad3.rou.xml",
        )
    with pytest.raises(ValueError):
        _generate(
            tmp_path,
            ContinuousDemandConfig(walk_allowance_s=500.0, estimation_margin_s=500.0),
            "bad4.rou.xml",
        )


def test_all_origins_cut_off_fails_fast_with_reasons(tmp_path):
    # Demand starts after every per-stop cutoff on B1/B2 (and B3's last is 1092):
    # start at 2000 s excludes every origin → fail fast, no silent zero demand.
    cfg = ContinuousDemandConfig(demand_start_s=2000.0)
    with pytest.raises(ValueError, match="no passengers|all origins"):
        _generate(tmp_path, cfg, "none.rou.xml")


def test_two_peaks_profile_changes_schedule_but_respects_cutoffs(tmp_path):
    flat_path, flat_meta = _generate(tmp_path, ContinuousDemandConfig(profile="flat"), "flat.rou.xml")
    peak_path, peak_meta = _generate(
        tmp_path, ContinuousDemandConfig(profile="two_peaks"), "peaks.rou.xml"
    )
    assert flat_path.read_bytes() != peak_path.read_bytes()
    assert peak_meta["profile"] == "two_peaks"
    t_safe = {(o["line"], o["stop"]): o["t_safe_s"] for o in peak_meta["origins"]}
    import xml.etree.ElementTree as ET

    for p in ET.parse(peak_path).getroot().findall("person"):
        line = p.attrib["id"].split("_")[1]
        origin = p.find("walk").attrib["busStop"]
        assert float(p.attrib["depart"]) <= t_safe[(line, origin)] + 0.011


def test_expected_counts_match_analytic_expectations(tmp_path):
    cfg = ContinuousDemandConfig()
    _, meta = _generate(tmp_path, cfg)
    expected_total = sum(o["expected"] for o in meta["origins"])
    assert 40.0 <= expected_total <= 52.0  # analytic ≈45.6 (P2.5.28C)
    # Generated counts per origin are Poisson-realized: sanity-bound each.
    for origin in meta["origins"]:
        assert origin["generated"] >= 0
        assert origin["t_safe_s"] == pytest.approx(
            origin["t_ff_last_s"] - 120.0, abs=0.15
        )
    assert sum(meta["by_line"].values()) == meta["total_passengers"]
    assert sum(o["generated"] for o in meta["origins"]) == meta["total_passengers"]
    # JSON-serializable metadata (persisted into run records by the adapter).
    json.dumps(meta)
