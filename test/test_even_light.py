"""Unit test for pipeline/even_light.py.

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_even_light.py" -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import even_light  # noqa: E402


class GainTest(unittest.TestCase):
    def test_exposure_changes_are_recovered_despite_reflections(self):
        rng = np.random.default_rng(4)
        gains, colours = rng.uniform(-0.25, 0.25, 30), rng.uniform(3, 5, 900)
        frame = np.repeat(np.arange(30), 300)
        point = np.concatenate([rng.choice(900, 300, replace=False) for _ in range(30)])
        value = colours[point] + gains[frame] + rng.normal(0, 0.02, 9000)
        value[rng.choice(9000, 700, replace=False)] += 0.8
        found = even_light.solve_gains(frame, point, value, 30, 900)
        error = (found - found.mean()) - (gains - gains.mean())
        self.assertLess(np.abs(error).max(), 0.05)


if __name__ == "__main__":
    unittest.main()
