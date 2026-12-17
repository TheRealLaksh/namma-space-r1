"""Tests for pipeline/remove_floaters.py: splats in space the cameras saw through are dropped, surfaces are kept."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import remove_floaters as rf  # noqa: E402


def scene():
    """Cameras on a line at x = 0..4, z = 0, y = 1.4 looking at a wall of points at z = 5 (y 0.2..2.2, x -1..5)."""
    cams = np.array([[x, 1.4, 0.0] for x in np.linspace(0, 4, 9)])
    wall = np.array([[x, y, 5.0] for x in np.linspace(-1, 5, 40) for y in np.linspace(0.2, 2.2, 15)])
    rays = [(c, wall) for c in cams]
    return {"cams": cams, "rays": rays, "pts": wall}


class FloaterTest(unittest.TestCase):
    def test_a_splat_in_the_middle_of_the_rays_is_a_floater_a_surface_splat_is_not(self):
        sp = scene()
        centers = np.array([
            [2.0, 1.3, 2.5],    # floating in the middle of the room: every ray passed through here
            [2.0, 1.3, 4.95],   # on the wall surface, next to the structure points
            [2.0, 1.3, -3.0],   # behind the cameras: no ray went there, we know nothing, so it stays
            [2.0, 3.5, 2.5],    # above every ray: unknown, stays
        ])
        floater, info = rf.find_floaters(centers, sp, size=0.10, min_rays=6)
        self.assertEqual(floater.tolist(), [True, False, False, False])
        self.assertGreater(info["crossed_voxels"], 0)

    def test_nothing_is_removed_when_the_model_has_no_rays_through_the_splat(self):
        sp = scene()
        floater, _ = rf.find_floaters(np.array([[9.0, 1.0, 9.0]]), sp, size=0.10, min_rays=6)
        self.assertFalse(floater.any())

    def test_a_door_panel_across_the_walked_path_is_cleared_but_the_floor_and_walls_stay(self):
        cams = np.array([[0.0, 1.5, z] for z in np.linspace(0, 3, 16)])       # walked straight through a doorway at z = 1.5
        centers = np.array([[0.05, 1.0, 1.5],    # the door panel left closed in other shots
                            [0.05, 0.02, 1.5],   # the floor under the walker
                            [0.05, 2.3, 1.5],    # the lintel above head height
                            [0.6, 1.0, 1.5]])    # the wall beside the doorway
        self.assertEqual(rf.walked_through(centers, cams).tolist(), [True, False, False, False])

    def test_a_jump_between_two_positions_is_not_treated_as_walked(self):
        cams = np.array([[0.0, 1.5, 0.0], [0.0, 1.5, 3.0]])
        self.assertFalse(rf.walked_through(np.array([[0.0, 1.0, 1.5]]), cams).any())

    def test_a_stray_point_hundreds_of_metres_away_does_not_break_the_grid(self):
        sp = scene()
        far = np.array([[400.0, 80.0, 900.0]])
        sp["pts"] = np.vstack([sp["pts"], far])
        sp["rays"].append((sp["cams"][0], far))
        centers = np.array([[2.0, 1.3, 2.5], [250.0, 40.0, 600.0]])
        floater, _ = rf.find_floaters(centers, sp, size=0.10, min_rays=6)
        self.assertEqual(floater.tolist(), [True, False])

    def test_a_structure_point_protects_the_voxel_and_its_neighbours(self):
        sp = scene()
        sp["pts"] = np.vstack([sp["pts"], [[2.0, 1.3, 2.5]]])        # a real point exactly where the floater was
        floater, _ = rf.find_floaters(np.array([[2.0, 1.3, 2.5], [2.05, 1.3, 2.5]]), sp, size=0.10, min_rays=6)
        self.assertFalse(floater.any())



class StructureTest(unittest.TestCase):
    def test_a_seat_beside_the_path_is_kept_and_haze_is_not(self):
        import remove_floaters as rf
        seat = np.array([[1.0, 0.8, 2.0], [1.05, 0.85, 2.0]])
        splats = np.array([[1.02, 0.82, 2.01], [1.0, 1.3, 2.4]])
        self.assertEqual(rf.on_structure(splats, seat).tolist(), [True, False])


if __name__ == "__main__":
    unittest.main()
