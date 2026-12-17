"""Unit tests for pipeline/select_frames.py (frames picked by camera movement).

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_select_frames.py" -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import select_frames as sf  # noqa: E402


class PickTest(unittest.TestCase):
    def test_turning_gets_more_frames_than_holding_still(self):
        move = np.r_[np.full(300, 0.001), np.full(300, 0.02)]
        kept = np.array(sf.pick(np.ones(600), move, 0.15, 6, 45))
        self.assertGreater((kept >= 300).sum(), 4 * (kept < 300).sum())

    def test_sharpest_frame_of_the_window_is_kept(self):
        sharp = np.ones(40)
        sharp[[7, 31]] = 9
        self.assertEqual(sf.pick(sharp, np.zeros(40), 0.15, 6, 20), [7, 31])

    def test_windows_respect_the_limits(self):
        fast = sf.pick(np.ones(600), np.full(600, 0.05), 0.01, 6, 45)
        still = sf.pick(np.ones(600), np.zeros(600), 0.15, 6, 45)
        self.assertEqual(len(fast), 100)
        self.assertEqual(len(still), 14)

    def test_share_reaches_the_target(self):
        rng = np.random.default_rng(1)
        scans = [(rng.random(n), rng.random(n) * 0.03) for n in (9000, 3000)]
        share = sf.choose_share(scans, 700, 6, 45)
        total = sum(len(sf.pick(s, m, share, 6, 45)) for s, m in scans)
        self.assertAlmostEqual(total, 700, delta=10)


if __name__ == "__main__":
    unittest.main()
