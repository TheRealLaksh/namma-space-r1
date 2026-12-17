"""Every gap between seat rows gets the walkway measured in the gap that was walked."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pipeline")]
from build_navgrid import rle_decode, rle_encode  # noqa: E402
from finish_venue3 import even_gaps  # noqa: E402


class EvenGaps(unittest.TestCase):
    def test_walked_gap_is_repeated(self):
        res, w, h = 0.05, 160, 140                                        # x across the hall (doors 6 m apart), z down the aisle
        x, z = (np.arange(w) + 0.5) * res - 1, (np.arange(h) + 0.5) * res - 1
        rows = np.r_[0.3, 1.0 + np.arange(4)]
        walk = np.zeros((h, w), np.uint8)
        walk[:, (np.abs(x) < 0.3) | (np.abs(x - 6) < 0.3)] = 1               # two aisles
        walk[(z > 1.7) & (z < 1.95)] = 1                                    # the gap in front of the row at 2 m was walked
        walk[np.ix_((z > 3.9) & (z < 4.2), (x > 2.8) & (x < 3.1))] = 1       # a phone held over the last row
        floor = np.repeat((100 - 20 * z).astype(np.int16)[:, None], w, 1)
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "nav.json"
            file.write_text(json.dumps({"size": [w, h], "origin": [-1, -1], "res": res, "navigable": rle_encode(walk), "cells": rle_encode(walk),
                                        "floorCm": rle_encode(floor), "stats": {}}))
            even_gaps(file, rows, np.zeros(2), np.array([1.0, 0]), np.array([0, 1.0]), 6.0)
            nav = json.loads(file.read_text())
        after = rle_decode(nav["navigable"], (h, w))
        middle = np.abs(x - 3).argmin()
        for r in rows[1:]:
            self.assertTrue(after[np.abs(z - (r - 0.18)).argmin(), middle], f"gap before {r} m is open")
            self.assertFalse(after[np.abs(z - (r + 0.1)).argmin(), middle], f"seat row at {r} m is solid")
        self.assertEqual(nav["stats"]["seat_gaps"]["gaps"], 4)
        self.assertEqual(nav["stats"]["seat_gaps"]["walked"], 1)


if __name__ == "__main__":
    unittest.main()
