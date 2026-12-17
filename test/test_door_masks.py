"""Tests for pipeline/door_masks.py: the door rectangle on the wall and clipping behind the camera."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import door_masks as dm  # noqa: E402


class DoorMaskTest(unittest.TestCase):
    def test_a_viewing_ray_meets_the_wall(self):
        hit = dm.on_wall(np.array([0.0, 1.5, 0.0]), np.array([0.2, 0.0, -1.0]), -2.0)
        np.testing.assert_allclose(hit, [0.4, 1.5, -2.0])
        with self.assertRaises(SystemExit):
            dm.on_wall(np.array([0.0, 1.5, 0.0]), np.array([0.0, 0.0, 1.0]), -2.0)

    def test_the_door_runs_from_the_floor_to_the_top_corners(self):
        corners = np.array([[1.0, 2.05, -2.0], [1.8, 2.0, -2.0], [1.82, 0.4, -2.0], [1.02, 0.3, -2.0]])
        rect = dm.door_rectangle(corners)
        self.assertAlmostEqual(rect[:, 1].min(), 0.02)
        self.assertAlmostEqual(rect[:, 1].max(), 2.025)
        self.assertAlmostEqual(rect[:, 0].min(), 1.01)
        self.assertAlmostEqual(rect[:, 0].max(), 1.81)

    def test_parts_behind_the_camera_are_clipped(self):
        square = np.array([[-1.0, -1.0, -1.0], [1.0, -1.0, -1.0], [1.0, 1.0, 3.0], [-1.0, 1.0, 3.0]])
        clipped = dm.clip_near(square, 0.5)
        self.assertEqual(len(clipped), 4)
        self.assertTrue((clipped[:, 2] >= 0.5 - 1e-9).all())
        self.assertEqual(len(dm.clip_near(square - [0, 0, 10], 0.5)), 0)

    def test_frame_numbers_come_from_the_file_name(self):
        self.assertEqual(dm.frame_number("frame_00344.jpg"), 344)


if __name__ == "__main__":
    unittest.main()
