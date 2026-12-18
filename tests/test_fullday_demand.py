"""Full-day dynamic demand (isolated): generation-level tests only.

Covers exact car totals, departure window, smooth-profile boundaries,
seed reproducibility, passenger profile normalization, and end-of-day
passenger accounting classification. No SUMO runs.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
INPUTS = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_visual_preview" / "inputs"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fullday_demand import (  # noqa: E402
    CAR_PERIODS,
    SCENARIO_TOTALS,
    _anchors,
    _multiplier_at,
    generate_fullday_car_routes,
    generate_incremental_car_demand_from_baseline,
    passenger_accounting_from_tracker,
    profile_integral,
    sample_departure_times,
)
from sumo_passenger_demand import (  # noqa: E402
    ContinuousDemandConfig,
    _profile_multiplier,
    generate_continuous_passenger_route_xml,
)
from network_profiles import get_network_profile  # noqa: E402

SCENARIO_FILES = {
    "S1": "routes_S1_low.rou.xml",
    "S2": "routes_S2_normal.rou.xml",
    "S3": "routes_S3_peak.rou.xml",
    "S4": "routes_S4_oversat.rou.xml",
}


def _vehicle_departs(path: Path) -> list[float]:
    root = ET.parse(path).getroot()
    return sorted(float(v.attrib["depart"]) for v in root.iter("vehicle"))


def test_car_totals_exact_and_window(tmp_path):
    for scenario, fname in SCENARIO_FILES.items():
        out = tmp_path / f"routes_{scenario}_fullday.rou.xml"
        meta = generate_fullday_car_routes(scenario, INPUTS / fname, out, seed=42)
        departs = _vehicle_departs(out)
        assert meta["count"] == SCENARIO_TOTALS[scenario]
        assert len(departs) == SCENARIO_TOTALS[scenario]
        assert departs == sorted(departs)
        assert 0.0 <= departs[0] and departs[-1] < 7200.0
        assert sum(meta["per_period"].values()) == SCENARIO_TOTALS[scenario]


def test_car_profile_integral_and_boundaries():
    assert abs(profile_integral() - 5186.25) < 1.0
    anchors = _anchors()
    assert _multiplier_at(0.0, anchors) == 0.35  # flat extrapolation to 06:00
    assert _multiplier_at(7200.0, anchors) == 0.30  # flat extrapolation to 22:00
    assert _multiplier_at(1125.0, anchors) == 1.0  # AM peak midpoint anchor
    # Smoothness: no jumps between adjacent sample points.
    prev = _multiplier_at(0.0, anchors)
    for t in range(60, 7201, 60):
        cur = _multiplier_at(float(t), anchors)
        assert abs(cur - prev) < 0.25
        prev = cur


def test_car_seed_reproducibility(tmp_path):
    a = sample_departure_times(200, seed=42)
    b = sample_departure_times(200, seed=42)
    c = sample_departure_times(200, seed=7)
    assert a == b
    assert a != c


def test_incremental_car_demand_isolated_and_scaled_from_baseline(tmp_path):
    baseline = INPUTS / "routes_F3_fullday.rou.xml"
    baseline_bytes = baseline.read_bytes()
    output = tmp_path / "run" / "car_additions.rou.xml"
    meta = generate_incremental_car_demand_from_baseline(
        baseline, output, increase_percent=50, seed=2718,
    )
    root = ET.parse(output).getroot()
    additions = list(root.findall("vehicle"))
    departures = [float(vehicle.attrib["depart"]) for vehicle in additions]
    assert departures == sorted(departures)

    assert meta["baseline_vehicle_count"] == 1515
    assert meta["added_vehicle_count"] == round(1515 * 0.5)
    assert len(additions) == meta["added_vehicle_count"]
    assert meta["effective_increase_percent"] == round(100 * len(additions) / 1515, 6)
    assert len({v.attrib["id"] for v in additions}) == len(additions)
    assert all(v.find("route") is not None for v in additions)
    assert baseline.read_bytes() == baseline_bytes


def test_passenger_profile_normalization_and_generation(tmp_path):
    # Integral of the normalized profile over u in [0, 1] is 1.0.
    n = 7200
    total = 0.0
    prev = _profile_multiplier("fullday_pax", 0.0)
    for i in range(1, n + 1):
        cur = _profile_multiplier("fullday_pax", i / n)
        total += (prev + cur) / 2 / n
        prev = cur
    assert abs(total - 1.0) < 0.01
    assert _profile_multiplier("fullday_pax", 0.0) == _profile_multiplier("fullday_pax", 225 / 7200)

    profile = get_network_profile("j2_accepted_v5")
    cfg = ContinuousDemandConfig(seed=42, profile="fullday_pax", respect_service_cutoffs=False)
    out1 = tmp_path / "pax1.rou.xml"
    out2 = tmp_path / "pax2.rou.xml"
    _p1, meta1 = generate_continuous_passenger_route_xml(
        profile, output_path=out1, config=cfg, simulation_end_s=7200, scenario="S3")
    _p2, _meta2 = generate_continuous_passenger_route_xml(
        profile, output_path=out2, config=cfg, simulation_end_s=7200, scenario="S3")
    deps1 = sorted(float(p.attrib["depart"]) for p in ET.parse(out1).getroot().iter("person"))
    deps2 = sorted(float(p.attrib["depart"]) for p in ET.parse(out2).getroot().iter("person"))
    assert deps1 == deps2  # seeded reproducibility
    assert 540 <= len(deps1) <= 660  # ~600 expected, Poisson variation only
    assert 0.0 <= deps1[0] and deps1[-1] <= 7200.0


def test_f3_scenario_wiring_and_files():
    from sumo_live_worker import BUS_ROUTE_FILES, SCENARIO_FILES, bus_routes_path_for_scenario

    assert SCENARIO_FILES["F3"] == "routes_F3_fullday.rou.xml"
    assert BUS_ROUTE_FILES["F3"] == "bus_routes_fullday.rou.xml"
    duty_file = bus_routes_path_for_scenario("F3")
    base_file = bus_routes_path_for_scenario("S3")
    assert duty_file.name == "bus_routes_fullday.rou.xml" and duty_file.is_file()
    assert base_file.name == "bus_routes_e4j_p0.rou.xml" and base_file.is_file()
    duty_root = ET.parse(duty_file).getroot()
    duty_ids = [v.attrib["id"] for v in duty_root.iter("vehicle")]
    assert len(duty_ids) == 111
    assert len(set(duty_ids)) == 111
    deps = [float(v.attrib["depart"]) for v in duty_root.iter("vehicle")]
    assert deps == sorted(deps)
    car_file = INPUTS / SCENARIO_FILES["F3"]
    assert len(list(ET.parse(car_file).getroot().iter("vehicle"))) == 1515


def test_effective_profile_and_duty_derived_ride_lines(tmp_path):
    from platform_shell.level5_terminology import LEVEL5_SCENARIO_LABELS
    from sumo_live_worker import bus_routes_path_for_scenario
    from sumo_passenger_demand import (
        effective_passenger_profile,
        is_passenger_demand_compatible,
    )

    assert LEVEL5_SCENARIO_LABELS["F3"] == "Normal Day — Full-Day Traffic & Transit"
    assert effective_passenger_profile("F3", "flat") == "fullday_pax"
    assert effective_passenger_profile("S3", "flat") == "flat"
    assert effective_passenger_profile("S3", "two_peaks") == "two_peaks"

    profile = get_network_profile("j2_accepted_v5")
    duty_file = bus_routes_path_for_scenario("F3")
    ok, reason = is_passenger_demand_compatible(profile, "F3", bus_routes_xml=duty_file)
    assert ok, reason
    ok_base, reason_base = is_passenger_demand_compatible(profile, "S3")
    assert ok_base, reason_base

    cfg = ContinuousDemandConfig(
        seed=42,
        profile=effective_passenger_profile("F3", "flat"),
        respect_service_cutoffs=False,
    )
    out = tmp_path / "pax_f3.rou.xml"
    generate_continuous_passenger_route_xml(
        profile, output_path=out, config=cfg, simulation_end_s=7200,
        scenario="F3", bus_routes_xml=duty_file,
    )
    duty_ids = {v.attrib["id"] for v in ET.parse(duty_file).getroot().iter("vehicle")}
    persons = list(ET.parse(out).getroot().iter("person"))
    assert 540 <= len(persons) <= 660
    for person in persons:
        line = person.attrib["id"].split("_")[1]
        for ride in person.iter("ride"):
            ride_ids = set(ride.attrib["lines"].split())
            assert ride_ids and ride_ids <= duty_ids
            assert all(i.startswith(line + "_") for i in ride_ids)


def test_dashboard_stop_display_names_and_fallback():
    import tkinter as tk

    from platform_shell.pages import AnalyticsDashboardPage
    from platform_shell.transit_network_page import APPROVED_STATION_DISPLAY_NAMES

    # Required spot checks + full 23-station mapping.
    for sid, expected in {
        "BS17": "El Salam",
        "BS10": "El Obour",
        "BS14": "El Waha",
        "BS12": "El Moltaqa",
        "BS19": "El Mawqef",
    }.items():
        assert AnalyticsDashboardPage._stop_display_name(sid) == expected
    for sid, expected in APPROVED_STATION_DISPLAY_NAMES.items():
        assert AnalyticsDashboardPage._stop_display_name(sid) == expected
    assert len(APPROVED_STATION_DISPLAY_NAMES) == 23
    # Unknown IDs fall back to the original ID, never a wrong name.
    assert AnalyticsDashboardPage._stop_display_name("XX99") == "XX99"

    # Sorting/counts remain keyed on internal IDs (unchanged calculations).
    svc = {"per_stop_waiting_s": {
        "BS17": {"mean_s": 600.0, "n": 10},
        "BS10": {"mean_s": 300.0, "n": 5},
        "BS03": {"mean_s": 300.0, "n": 4},
    }}
    rows = AnalyticsDashboardPage._stop_waiting_rows(svc)
    assert rows == [("BS17", 10.0, 10), ("BS03", 5.0, 4), ("BS10", 5.0, 5)] or rows[0][0] == "BS17"
    assert rows[0] == ("BS17", 10.0, 10)

    # Rendered bar labels use display names, never raw IDs (both layouts).
    root = tk.Tk()
    root.withdraw()
    try:
        for width in (900, 300):
            canvas = tk.Canvas(root, width=width, height=200)
            canvas.pack()
            AnalyticsDashboardPage._draw_stop_bars(
                canvas, [("BS17", 10.0, 10), ("BS10", 5.0, 5)], width, 200, l5_plain=True
            )
            texts = [
                str(canvas.itemcget(i, "text"))
                for i in canvas.find_all() if canvas.type(i) == "text"
            ]
            joined = " | ".join(texts)
            assert "El Salam" in joined and "El Obour" in joined
            assert "BS17" not in joined and "BS10" not in joined
            canvas.destroy()
    finally:
        root.destroy()

    # Concise findings worst-stop text also uses the display name.
    findings = AnalyticsDashboardPage._concise_findings(
        {
            "level_id": "level5",
            "groups": [{"cards": [
                {"key": "avg_waiting_time_min", "raw": 2.0},
                {"key": "avg_journey_time_min", "raw": 9.0},
                {"key": "avg_in_vehicle_time_min", "raw": 5.0},
                {"key": "avg_walking_time_min", "raw": 1.0},
                {"key": "sim_time_s", "raw": 7200.0},
            ]}],
            "config_summary": [("Simulation duration", "7200 s")],
        },
        {"per_stop_waiting_s": {"BS17": {"mean_s": 600.0, "n": 10}}},
    )
    assert any("El Salam" in text for _k, text in findings)
    assert not any("BS17" in text for _k, text in findings)


def test_passenger_end_of_day_accounting():
    snap = SimpleNamespace(
        departed_total=600, completed_total=540, failed_removed_total=10,
        waiting_pax=30, onboard_pax=15, walking_pax=5,
        still_waiting_at_end=30, still_onboard_at_end=15,
    )
    acc = passenger_accounting_from_tracker(snap)
    assert acc.departed == 600
    assert acc.completed == 540
    assert acc.failed_removed == 10
    assert acc.outstanding == 50  # walking + waiting + onboard, neither served nor failed
    assert acc.completion_rate == 540 / 600
    assert acc.service_failure_rate == 10 / 600
    assert acc.uncompleted_at_22_rate == (5 + 30 + 15 + 10) / 600
    assert acc.unserved_at_end_rate == (30 + 10) / 600
    # Conservation: every departed passenger is in exactly one bucket.
    assert acc.completed + acc.failed_removed + acc.outstanding == acc.departed
