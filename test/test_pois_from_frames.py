"""Tests for scripts/pois_from_frames.py: depth comes from the points around the picked pixel, never guessed."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pois_from_frames as pf  # noqa: E402


class LiftTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.px = rng.uniform(-20, 20, (40, 2)) + [400, 300]
        self.depth = np.full(40, 2.0)
        self.depth[:5] = 9.0                                  # a few background points seen past the object

    def test_the_median_depth_ignores_background_points(self):
        depth, used = pf.lift(np.array([400.0, 300.0]), self.px, self.depth, radius=40, min_points=5)
        self.assertEqual(depth, 2.0)
        self.assertEqual(used, 40)

    def test_the_window_widens_once_when_points_are_scarce(self):
        depth, _ = pf.lift(np.array([470.0, 300.0]), self.px, self.depth, radius=40, min_points=5)
        self.assertEqual(depth, 2.0)

    def test_no_support_means_no_position(self):
        depth, used = pf.lift(np.array([900.0, 900.0]), self.px, self.depth, radius=40, min_points=5)
        self.assertIsNone(depth)
        self.assertEqual(used, 0)


if __name__ == "__main__":
    unittest.main()
