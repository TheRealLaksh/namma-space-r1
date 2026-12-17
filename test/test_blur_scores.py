"""Unit test for pipeline/blur_scores.py and the blur switch-off rules of pipeline/assemble_set.py.

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_blur_scores.py" -v
"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import assemble_set  # noqa: E402
import blur_scores  # noqa: E402


class BlurTest(unittest.TestCase):
    def test_blur_lowers_sharpness(self):
        rng = np.random.default_rng(0)
        grey = (rng.random((540, 960)) * 255).astype(np.uint8)
        blurred = cv2.blur(grey, (15, 1))                            # sideways motion blur
        self.assertLess(blur_scores.sharpness(blurred), 0.2 * blur_scores.sharpness(grey))

    def test_relative_flags_the_soft_one(self):
        scores = np.array([100, 110, 20, 105, 95.0])
        rel = blur_scores.relative(scores, np.arange(5) / 3)
        self.assertLess(rel[2], 0.3)
        self.assertGreater(rel[0], 0.8)

    def test_choose_takes_sharpest_per_window_and_more_when_fast(self):
        scores = np.zeros(60)
        scores[[3, 17]] = 10
        picks = blur_scores.choose(scores, np.zeros(60), 30, 3, 6, 12)
        self.assertEqual(len(picks), 6)
        self.assertIn(3, picks)
        self.assertIn(17, picks)
        self.assertEqual(len(blur_scores.choose(scores, np.full(60, 20.0), 30, 3, 6, 12)), 12)

    def test_switch_off_keeps_held_out_and_lonely_frames(self):
        names = [f"frame_{k:05d}.jpg" for k in range(40)]
        scores = {n: {"clip": "A", "t": k / 3, "soft": False, "relative": 1.0} for k, n in enumerate(names)}
        for k in (5, 20, 19):
            scores[names[k]].update(soft=True, relative=0.2)
        scores[names[38]].update(clip="B", t=99, soft=True, relative=0.2)  # only picture of clip B
        off, kept = assemble_set.switched_off(names, scores, near=1.0, cap=0.15)
        self.assertEqual(off, [names[5]])
        self.assertEqual(kept[names[20]], "held-out position")
        self.assertEqual(kept[names[19]], "held-out position")
        self.assertEqual(kept[names[38]], "only picture of that moment")


if __name__ == "__main__":
    unittest.main()
