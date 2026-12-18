"""Focused checks for camera dimensions used by the real Tk Canvas."""

from __future__ import annotations

import unittest

from visualization.urban_model import ViewportTransform


class ViewportResponsiveTests(unittest.TestCase):
    def test_resize_uses_actual_canvas_dimensions_without_virtual_minimum(self) -> None:
        camera = ViewportTransform(0, 1800, canvas_width=1200, canvas_height=520)
        camera.resize(737, 372)
        self.assertEqual((camera.canvas_width, camera.canvas_height), (737.0, 372.0))
        self.assertGreater(camera.base_scale, 0)

    def test_tiny_initial_canvas_dimensions_remain_valid_until_configure(self) -> None:
        camera = ViewportTransform(0, 1800, canvas_width=1, canvas_height=1)
        self.assertEqual((camera.canvas_width, camera.canvas_height), (1.0, 1.0))
        camera.resize(1040, 285)
        self.assertEqual((camera.canvas_width, camera.canvas_height), (1040.0, 285.0))


if __name__ == "__main__":
    unittest.main()
