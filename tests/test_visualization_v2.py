"""Focused regression tests for Top-Down 2D Bus Simulation Visualization V2."""

import json
import unittest
from pathlib import Path

import pytest

from visualization.top_down_v2 import build_v2_simulation_inputs
from visualization.v2_model import (
    BusTrackInterpolator,
    NUM_SEGMENTS,
    NUM_STOPS,
    ROUTE_LENGTH_KM,
    RouteGeometry,
    SCHEMATIC_LAYOUTS,
    compute_decorative_cars,
    evaluate_signal_phase,
    expand_bidirectional_signals,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def v2_sample_output_path(tmp_path):
    """Hermetic sample SimulationOutput generated in-test (tmp_path only).

    Replaces the former dependency on a manual-run artifact
    (``outputs/interactive_runs/run_033/simulation_output.json``), which
    was not part of the repository. The output is produced by the real
    SimPy engine with phase-controlled signals, so both-direction
    signal-delay traversals and non-terminal dwelling snapshots exist.
    """
    from simulation.engine import run_simulation
    from visualization.urban_model import build_urban_simulation_inputs

    config, route_data, _ui_meta = build_urban_simulation_inputs(
        "S0", use_phase_signals=True
    )
    output = run_simulation(
        config=config,
        route_data=route_data,
        scenario_id="S0",
        run_id="v2_fixture",
        random_seed=int(config["simulation"]["base_seed"]),
    )
    path = tmp_path / "simulation_output.json"
    path.write_text(json.dumps(output), encoding="utf-8")
    return path


class TestVisualizationV2(unittest.TestCase):
    def test_bidirectional_signal_expansion_when_direction_omitted(self):
        route_data = json.loads(
            (PROJECT_ROOT / "data" / "assumption_profile" / "route_data.json").read_text(encoding="utf-8")
        )
        expanded = expand_bidirectional_signals(route_data["signals"])
        # 4 directionless signals in route_data.json -> 8 directed signals (4 outbound + 4 inbound)
        self.assertEqual(len(expanded), 8)
        out_indices = sorted(s["segment_index"] for s in expanded if s["direction"] == "outbound")
        in_indices = sorted(s["segment_index"] for s in expanded if s["direction"] == "inbound")
        self.assertEqual(out_indices, [3, 7, 11, 15])
        self.assertEqual(in_indices, [3, 7, 11, 15])

    def test_all_20_stops_represented_across_all_schematic_layouts(self):
        route_data = json.loads(
            (PROJECT_ROOT / "data" / "assumption_profile" / "route_data.json").read_text(encoding="utf-8")
        )
        for layout_key in SCHEMATIC_LAYOUTS:
            with self.subTest(layout=layout_key):
                geom = RouteGeometry(layout_key, 1280, 720)
                stops = geom.stop_positions(route_data["stops"])
                self.assertEqual(len(stops), NUM_STOPS)
                self.assertEqual(stops[0]["stop_id"], "ST01")
                self.assertEqual(stops[-1]["stop_id"], "ST20")
                self.assertAlmostEqual(stops[0]["distance_km"], 0.0)
                self.assertAlmostEqual(stops[-1]["distance_km"], ROUTE_LENGTH_KM)

    def test_toolbar_input_builder_updates_real_simulation_parameters(self):
        cfg, rd = build_v2_simulation_inputs("straight", bus_count=8, signal_count=3, traffic_volume=500)
        self.assertEqual(cfg["fleet"]["fleet_size"], 8)
        self.assertEqual(len(cfg["fleet"]["departure_schedule_min"]), 8)
        self.assertEqual(rd["segments"][0]["outbound_volume"], 500.0)
        self.assertEqual(rd["segments"][0]["inbound_volume"], 500.0)
        self.assertEqual(len(rd["signals"]), 6)  # 3 bidirectional pairs
        self.assertEqual(rd["signal_control"], "phase")


def test_traversal_exact_signal_wait_and_resume_for_both_directions(v2_sample_output_path):
    output = json.loads(v2_sample_output_path.read_text(encoding="utf-8"))
    interp = BusTrackInterpolator(output, phase_controlled=True)

    for direction in ("outbound", "inbound"):
        tr = next(
            t
            for t in output["segment_traversals"]
            if t["direction"] == direction and float(t["signal_delay_min"]) > 0.05
        )
        bus_id = tr["bus_id"]
        seg_idx = int(tr["segment_index"])
        expected_sig_km = (seg_idx + 0.5) * ROUTE_LENGTH_KM / NUM_SEGMENTS
        entry_t = float(tr["entry_time_min"])
        travel_t = float(tr["travel_time_min"])
        sig_delay = float(tr["signal_delay_min"])
        sig_arr = entry_t + travel_t * 0.5
        sig_rel = sig_arr + sig_delay

        # Before signal arrival: moving, not waiting
        s_before = {s.bus_id: s for s in interp.state_at(sig_arr - 0.02)}[bus_id]
        assert not s_before.waiting_at_signal
        assert s_before.direction == direction

        # During signal wait: held at exact signal midpoint with waiting_at_signal=True
        s_wait = {s.bus_id: s for s in interp.state_at(sig_arr + sig_delay * 0.5)}[bus_id]
        assert s_wait.waiting_at_signal
        assert s_wait.distance_km == pytest.approx(expected_sig_km, abs=1e-5)

        # Immediately after signal release: resumes moving in travel direction
        s_after = {s.bus_id: s for s in interp.state_at(sig_rel + 0.02)}[bus_id]
        assert not s_after.waiting_at_signal
        if direction == "outbound":
            assert s_after.distance_km > expected_sig_km
        else:
            assert s_after.distance_km < expected_sig_km


def test_station_dwelling_preserves_stop_id_and_position(v2_sample_output_path):
    output = json.loads(v2_sample_output_path.read_text(encoding="utf-8"))
    interp = BusTrackInterpolator(output, phase_controlled=True)
    dwell_snap = next(
        p
        for p in output["positions"]
        if p["status"] == "dwelling" and p["current_stop_id"] not in (None, "ST01", "ST20")
    )
    t = float(dwell_snap["time_min"])
    state = {s.bus_id: s for s in interp.state_at(t)}[dwell_snap["bus_id"]]
    assert state.status == "dwelling"
    assert state.current_stop_id == dwell_snap["current_stop_id"]
    assert not state.waiting_at_signal


def test_interpolation_no_teleportation_or_false_reversal(v2_sample_output_path):
    output = json.loads(v2_sample_output_path.read_text(encoding="utf-8"))
    interp = BusTrackInterpolator(output, phase_controlled=True)
    expected_buses = sorted(b["bus_id"] for b in output["buses"])
    prev_by_bus = {}

    for step in range(0, 721):
        t = step * 0.25
        states = interp.state_at(t)
        assert [s.bus_id for s in states] == expected_buses
        for state in states:
            if state.bus_id in prev_by_bus:
                prev = prev_by_bus[state.bus_id]
                if prev.direction == state.direction:
                    delta = state.distance_km - prev.distance_km
                    if state.direction == "outbound":
                        assert delta >= -1e-6
                        assert delta <= 0.5
                    else:
                        assert delta <= 1e-6
                        assert delta >= -0.5
            prev_by_bus[state.bus_id] = state


def test_signal_phase_formula_and_decorative_car_spacing(v2_sample_output_path):
    assert evaluate_signal_phase(0.10, 0, "outbound", 1.5, 0.5, phase_controlled=True) == "green"
    assert evaluate_signal_phase(0.68, 0, "outbound", 1.5, 0.5, phase_controlled=True) == "amber"
    assert evaluate_signal_phase(1.00, 0, "outbound", 1.5, 0.5, phase_controlled=True) == "red"
    assert evaluate_signal_phase(0.10, 0, "outbound", 1.5, 0.5, phase_controlled=False) == "average_delay"

    output = json.loads(v2_sample_output_path.read_text(encoding="utf-8"))
    interp = BusTrackInterpolator(output, phase_controlled=True)
    bus_states = interp.state_at(15.0)
    cars = compute_decorative_cars(15.0, bus_states, car_count=12, phase_controlled=True)
    assert len(cars) == 12
    assert all(c.is_decorative for c in cars)


if __name__ == "__main__":
    unittest.main()
