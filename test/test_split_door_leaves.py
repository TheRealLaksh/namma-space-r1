"""Unit tests for split_door_leaves.py: which splats are the leaf, and which way the hinge turns it."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from door_set import Door  # noqa: E402
from split_door_leaves import hinge_of, leaf_hits  # noqa: E402

# a leaf 0.9 wide and 2.1 high in the plane z = 0, hinge on x = 0, hall on the z < 0 side (y down, like COLMAP)
SPEC = {"name": "Door T", "corners": [[0, -2.1, 0], [0.9, -2.1, 0], [0.9, 0, 0], [0, 0, 0]], "angle": 95,
        "box": [-0.3, 2.3, -0.1, 1.0, -0.3, 1.35]}
DOOR = Door(SPEC, np.array([0.5, -1.5, -3.0]))


def turn(p, axis, origin, degrees):
    a, k, v = np.radians(degrees), np.asarray(axis), np.asarray(p) - origin
    return origin + v * np.cos(a) + np.cross(k, v) * np.sin(a) + k * (k @ v) * (1 - np.cos(a))


class SplitDoorLeaves(unittest.TestCase):
    def test_leaf_takes_both_faces_but_not_the_other_leaf_or_floor(self):
        pts = np.array([[0.45, -1.0, 0.03], [0.45, -1.0, -0.03], [0.45, -1.0, 0.5],   # faces in, 0.5 m off out
                        [1.3, -1.0, 0.0], [0.45, 0.05, 0.0], [-0.05, -1.0, 0.0]])     # other leaf, floor, frame
        self.assertEqual(leaf_hits(DOOR, pts, 0.12).tolist(), [True, True, False, False, False, False])

    def test_opening_swings_the_free_edge_away_from_the_hall(self):
        h = hinge_of(DOOR)
        free = np.array([0.9, -1.0, 0.0])
        moved = turn(free, h["axis"], np.array(h["hinge"]), 90)
        self.assertGreater(moved[2], 0.8)                     # on the landing side, a leaf width from the wall
        self.assertAlmostEqual(moved[0], 0.0, places=6)       # straight out from the hinge
        self.assertGreater(np.array(h["out"]) @ [0, 0, 1], 0.99)
        self.assertEqual(h["open_deg"], 95)


if __name__ == "__main__":
    unittest.main()
