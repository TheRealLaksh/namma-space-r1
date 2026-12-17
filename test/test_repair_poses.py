"""Tests for pipeline/repair_poses.py: only cameras clearly raised above the walking height are suspects."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import repair_poses as rp  # noqa: E402


class RaisedCameraTest(unittest.TestCase):
    def test_a_stretch_placed_a_metre_too_high_is_found(self):
        heights = np.r_[np.full(50, 1.4), np.full(10, 2.4), 1.7, 0.7]
        high = rp.raised_cameras(heights, floor=0.0, usual=1.4)
        self.assertEqual(np.flatnonzero(high).tolist(), list(range(50, 60)))

    def test_crouching_and_small_lifts_are_normal(self):
        heights = np.array([1.4, 0.6, 1.75, 1.2])
        self.assertFalse(rp.raised_cameras(heights, floor=0.0, usual=1.4).any())

    def test_the_rule_does_not_depend_on_model_units(self):
        high = rp.raised_cameras(np.array([-0.1, 2.1]), floor=-3.0, usual=-0.1)
        self.assertEqual(high.tolist(), [False, True])


class JumpedCamerasTest(unittest.TestCase):
    """The rule used for venues with steps."""
    UP = np.array([0.0, 1.0, 0.0])

    def walk(self):
        x = np.arange(0, 30, 0.25)                                              # lobby, steps up, landing, down to a lower hall
        return np.c_[x, 1.4 + np.interp(x, [8, 10.4, 16, 20], [0, 1.2, 1.2, 0.1]), 0 * x]

    def test_climbing_steps_is_not_a_fault(self):
        c = self.walk()
        self.assertFalse(rp.jumped_cameras(c, self.UP, 1.4).any())
        self.assertTrue(rp.raised_cameras(c[:, 1], 0.0, 1.4).any(), "the flat-floor rule would delete the landing")

    def test_a_stretch_that_jumps_up_and_back_is_found(self):
        c = self.walk()
        c[60:72, 1] += 0.9
        self.assertEqual(np.flatnonzero(rp.jumped_cameras(c, self.UP, 1.4)).tolist(), list(range(60, 72)))

    def test_a_new_clip_started_elsewhere_is_kept(self):
        c = np.r_[self.walk()[:40], self.walk()[50:70], self.walk()[80:]]
        self.assertFalse(rp.jumped_cameras(c, self.UP, 1.4).any())


if __name__ == "__main__":
    unittest.main()
