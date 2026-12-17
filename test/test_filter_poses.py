"""Tests for pipeline/filter_poses.py: only wrongly placed cameras are dropped (stdlib unittest + numpy)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import filter_poses as fp  # noqa: E402


def walk(n=200, seed=1):
    """A smooth walk around a room with a little hand shake."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 2 * np.pi, n)
    path = np.c_[3 * np.cos(t), np.zeros(n), 2 * np.sin(t)]
    return path + rng.normal(0, 0.01, path.shape), np.full(n, 2000)


class BadCameraTest(unittest.TestCase):
    def test_a_smooth_walk_is_kept_whole(self):
        centres, obs = walk()
        self.assertEqual(int(fp.bad_cameras(centres, obs).sum()), 0)

    def test_isolated_and_short_runs_of_far_cameras_are_dropped(self):
        centres, obs = walk()
        centres[40] += [80, 5, -60]
        centres[100:103] += [[200, 0, 90], [-150, 3, 40], [60, -2, 300]]
        bad = fp.bad_cameras(centres, obs)
        self.assertEqual(sorted(np.flatnonzero(bad).tolist()), [40, 100, 101, 102])

    def test_cameras_that_see_almost_nothing_are_dropped(self):
        centres, obs = walk()
        obs[7] = 3
        self.assertEqual(np.flatnonzero(fp.bad_cameras(centres, obs)).tolist(), [7])

    def test_a_normal_pause_or_step_between_clips_is_not_an_error(self):
        centres, obs = walk()
        centres[90:110] = centres[90]                      # standing still in a doorway
        self.assertEqual(int(fp.bad_cameras(centres, obs).sum()), 0)


if __name__ == "__main__":
    unittest.main()
