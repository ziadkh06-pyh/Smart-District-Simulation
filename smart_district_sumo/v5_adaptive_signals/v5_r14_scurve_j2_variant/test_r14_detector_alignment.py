"""Focused unit tests for R14 S-curve det_J2_app_R14 alignment."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

VAR_DIR = Path(__file__).resolve().parent
if str(VAR_DIR) not in sys.path:
    sys.path.insert(0, str(VAR_DIR))

from run_r14_j2_safety_pilot import J2_DIR, _write_detectors, det_j2_app_r14_bounds


def _lane_length(net_path: Path, edge_id: str, lane_id: str) -> float:
    root = ET.parse(net_path).getroot()
    for edge in root.findall("edge"):
        if edge.get("id") == edge_id:
            for lane in edge.findall("lane"):
                if lane.get("id") == lane_id:
                    return float(lane.get("length"))
    raise AssertionError(f"Lane {lane_id} not found in {net_path}")


class TestR14DetectorAlignment(unittest.TestCase):
    def test_bounds_mapping(self) -> None:
        self.assertEqual(det_j2_app_r14_bounds("j2_accepted"), ("387.40", "432.40"))
        self.assertEqual(det_j2_app_r14_bounds("j2_r14_scurve"), ("391.51", "436.51"))
        with self.assertRaises(ValueError):
            det_j2_app_r14_bounds("invalid_arm")

    def test_generated_detectors_match_compiled_stop_line_and_45m_coverage(self) -> None:
        cases = (
            ("j2_accepted", J2_DIR / "smart_district_j2_proto.net.xml", 387.40, 432.40),
            ("j2_r14_scurve", VAR_DIR / "smart_district_j2_r14_scurve.net.xml", 391.51, 436.51),
        )
        for arm, net_path, expected_pos, expected_end in cases:
            lane_len = _lane_length(net_path, "R14_J3_J2", "R14_J3_J2_0")
            with tempfile.TemporaryDirectory() as tmp:
                files = _write_detectors(Path(tmp), arm)
                self.assertEqual(len(files), 3)
                for fp in files:
                    self.assertTrue(Path(fp).exists())
                j2_root = ET.parse(Path(tmp) / "j2_detectors.add.xml").getroot()
                dets = {d.get("id"): d for d in j2_root.findall("laneAreaDetector")}
                self.assertIn("det_J2_app_R14", dets)
                self.assertIn("det_J2_exit_R05", dets)

                app = dets["det_J2_app_R14"]
                pos = float(app.get("pos"))
                end_pos = float(app.get("endPos"))
                self.assertAlmostEqual(pos, expected_pos, places=2)
                self.assertAlmostEqual(end_pos, expected_end, places=2)
                self.assertAlmostEqual(end_pos - pos, 45.00, places=2)
                self.assertAlmostEqual(lane_len - end_pos, 0.00, places=2)
                self.assertEqual(app.get("lane"), "R14_J3_J2_0")
                self.assertEqual(app.get("vTypes"), "smart_bus")


if __name__ == "__main__":
    unittest.main()
