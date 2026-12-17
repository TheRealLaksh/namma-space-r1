"""Tests for pipeline/clean_splat.py: the web budget drops the least visible splats first."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import clean_splat as cs  # noqa: E402


class BudgetTest(unittest.TestCase):
    def test_the_faintest_smallest_splats_go_first(self):
        keep = np.array([True, True, True, True, False])
        opacity = np.array([0.9, 0.1, 0.9, 0.5, 0.99])
        scale = np.array([[1, 1, 1], [1, 1, 1], [0.01, 0.01, 1], [1, 1, 1], [5, 5, 5]], float)
        out = cs.within_budget(keep, opacity, scale, 2)
        self.assertEqual(out.tolist(), [True, False, False, True, False])

    def test_no_budget_or_enough_room_changes_nothing(self):
        keep = np.array([True, False, True])
        for budget in (0, 2, 10):
            self.assertEqual(cs.within_budget(keep, np.ones(3), np.ones((3, 3)), budget).tolist(), keep.tolist())


if __name__ == "__main__":
    unittest.main()
