"""Unit tests for scale_from_strips.py and the triangulation in leaf_masks.py.

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_strips.py" -v
"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pipeline")]
import scale_from_strips as ss  # noqa: E402


class StripTest(unittest.TestCase):
    def picture(self):
        p = np.full((900, 1600, 3), 150, np.uint8)
        cv2.line(p, (400, 500), (1200, 560), (210, 110, 20), 18)
        return p

    def test_ends_are_found_from_rough_marks(self):
        ends = ss.strip_ends(self.picture(), np.array([[420, 480], [1180, 580]], float))
        self.assertLess(np.abs(ends - [[400, 500], [1200, 560]]).max(), 14)

    def test_order_follows_the_marks(self):
        ends = ss.strip_ends(self.picture(), np.array([[1180, 580], [420, 480]], float))
        self.assertGreater(ends[0][0], ends[1][0])

    def test_no_strip_gives_nothing(self):
        self.assertIsNone(ss.strip_ends(np.full((900, 1600, 3), 150, np.uint8), np.array([[420, 480], [1180, 580]], float)))


if __name__ == "__main__":
    unittest.main()
