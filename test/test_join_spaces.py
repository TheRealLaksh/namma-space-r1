"""Unit tests for joining two solved spaces (join_spaces.py), removing strays (drop_strays.py) and adding frames (densify.py).

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_join_spaces.py" -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import densify  # noqa: E402
import drop_strays  # noqa: E402
import join_spaces as js  # noqa: E402


def turn(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


class JoinTest(unittest.TestCase):
    def test_similarity_survives_wrong_cameras(self):
        rng = np.random.default_rng(2)
        a = rng.random((40, 3)) * 5
        b = 0.8 * a @ turn(0.7).T + [3, 1, -2]
        b[:8] += 4
        s, r, t, ok = js.robust_similarity(a, b, 0.1, rounds=300)
        self.assertAlmostEqual(s, 0.8, places=4)
        np.testing.assert_allclose(r, turn(0.7), atol=1e-6)
        self.assertEqual(ok.sum(), 32)

    def test_camera_in_the_wrong_place_is_found(self):
        rng = np.random.default_rng(3)
        k = np.array([[1200.0, 0, 800], [0, 1200, 450], [0, 0, 1]])
        points = np.c_[rng.uniform(-3, 3, 80), rng.uniform(-1, 1, 80), rng.uniform(4, 9, 80)]
        true = {i: (turn(0.05 * i), np.array([0.3 * i, 0.02 * i, 0.0])) for i in range(6)}
        keys = {}
        for i, (r, c) in true.items():
            p = (points - c) @ r.T @ k.T
            keys[i] = p[:, :2] / p[:, 2:]
        same = np.c_[np.arange(80), np.arange(80)]
        pairs = {(a, b): same for a in range(6) for b in range(a + 1, 6)}
        placed = dict(true)
        placed[4] = (turn(0.9), np.array([0.0, 2.0, 1.0]))
        alive, _ = js.agreeing(placed, dict.fromkeys(range(6), k), pairs, keys)
        self.assertEqual(alive, {0, 1, 2, 3, 5})


class WalkTest(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(200) * 0.8
        self.c = np.c_[self.t * 0.1, np.zeros(200), np.zeros(200)]

    def test_short_stray_stretch_is_dropped(self):
        self.c[60:72, 2] += 4
        mask = drop_strays.on_the_walk(self.t, self.c, 0.9)
        self.assertEqual(list(np.flatnonzero(~mask)), list(range(60, 72)))

    def test_long_stretch_after_one_break_is_kept(self):
        self.c[120:, 2] += 4
        self.assertTrue(drop_strays.on_the_walk(self.t, self.c, 0.9).all())


class PairListTest(unittest.TestCase):
    def test_weak_stretch_meets_only_its_neighbours_and_the_named_frames(self):
        times = {f"f{i:03d}": ["R01_Hall.MP4", float(i)] for i in range(100)}
        times.update({"d1": ["R05_Lobby.MP4", 930.0], "d2": ["R05_Lobby.MP4", 100.0]})
        spec = {"clip": "R01_Hall", "stretches": [[40, 50]], "seen_from": [["R05", 925, 958]]}
        pairs = densify.pair_list(times, spec, thin=1)
        self.assertIn(("f045", "d1"), pairs)
        self.assertNotIn("d2", {n for p in pairs for n in p})
        self.assertNotIn(("f000", "f045"), pairs)
        self.assertIn(("f038", "f041"), pairs)


if __name__ == "__main__":
    unittest.main()
