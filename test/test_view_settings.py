"""Tests for pipeline/view_settings.py: the starting view and background come from the capture."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import view_settings as vs  # noqa: E402

IDENTITY = {"scale": 1.0, "rotation": [180, 0, 0], "offset": [0, 1.5, 0]}


class ViewSettingsTest(unittest.TestCase):
    def test_a_camera_looking_forward_in_the_colmap_frame_faces_minus_z_in_the_viewer(self):
        position, yaw = vs.camera_view(np.eye(3), np.zeros(3), IDENTITY)
        self.assertEqual(position.tolist(), [0.0, 1.5, 0.0])
        self.assertAlmostEqual(yaw, 0.0, places=6)

    def test_the_background_is_the_tone_of_bright_high_surfaces(self):
        n = 1000
        heights = np.r_[np.full(n, 2.2), np.full(n, 0.5)]
        colours = np.r_[np.tile([0.8, 0.75, 0.6], (n, 1)), np.tile([0.1, 0.1, 0.1], (n, 1))]
        tone = vs.background_tone(heights, colours)
        r, g, b = (int(tone[i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(r > g > b and r > 160)

    def test_without_enough_high_surfaces_a_neutral_tone_is_used(self):
        self.assertEqual(vs.background_tone(np.zeros(10), np.zeros((10, 3))), "#bdb8ab")


if __name__ == "__main__":
    unittest.main()
