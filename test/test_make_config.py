"""Tests for pipeline/make_config.py: the model must come out upright, on the floor and at the right scale
whatever way COLMAP's arbitrary frame happens to be rotated (stdlib unittest + numpy)."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import make_config as mc  # noqa: E402


def rot(axis, deg):
    a = np.radians(deg)
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K


def make_world(Q, unit_scale, seed=3):
    """A flat world (floor y=0, a tabletop layer at 0.75 m, walls) with a camera walking through it, then put into an
    arbitrary frame: model = unit_scale * Q @ world. Returns (cams, ups, fwds, pts, world_pts_for_floor)."""
    rng = np.random.default_rng(seed)
    floor = np.c_[rng.uniform(0, 6, 4000), np.zeros(4000), rng.uniform(0, 4, 4000)]
    table = np.c_[rng.uniform(1, 2, 800), np.full(800, 0.75), rng.uniform(1, 2, 800)]
    walls = np.c_[rng.uniform(0, 6, 3000), rng.uniform(0, 2.4, 3000), np.zeros(3000)]
    walls2 = np.c_[np.zeros(3000), rng.uniform(0, 2.4, 3000), rng.uniform(0, 4, 3000)]
    world_pts = np.concatenate([floor, table, walls, walls2])
    t = np.linspace(0, 6.28, 120)
    cams_w = np.c_[3 + 2 * np.cos(t), np.full(120, 1.4), 2 + 1.2 * np.sin(t)]
    yaw = t + 1.0
    pitch = np.radians(-18)                                   # lens tilted down, as the SOP asks
    fwd_w = np.c_[-np.sin(yaw) * np.cos(pitch), np.full(120, np.sin(pitch)), -np.cos(yaw) * np.cos(pitch)]
    up_w = np.c_[np.sin(yaw) * np.sin(pitch), np.full(120, np.cos(pitch)), np.cos(yaw) * np.sin(pitch)]
    f = lambda v: unit_scale * v @ Q.T
    g = lambda v: v @ Q.T
    return f(cams_w), g(up_w), g(fwd_w), f(world_pts), world_pts, f


class MakeConfigTest(unittest.TestCase):
    def check(self, Q, unit_scale):
        cams, ups, fwds, pts, world_pts, f = make_world(Q, unit_scale)
        cfg = mc.build_config(cams, ups, fwds, pts)
        R = mc.euler_xyz_to_rotation(cfg["rotation"])
        viewer = lambda p: cfg["scale"] * p @ R.T + np.array(cfg["offset"])
        floor_y = viewer(pts)[np.isclose(world_pts[:, 1], 0)][:, 1]
        self.assertLess(abs(np.median(floor_y)), 0.03, "the floor must sit at y = 0")
        self.assertLess(floor_y.std(), 0.03, "the floor must be flat (the model is upright)")
        table_y = viewer(pts)[np.isclose(world_pts[:, 1], 0.75)][:, 1]
        self.assertLess(abs(np.median(table_y) - 0.75), 0.06, "a tabletop is not mistaken for the floor")
        cam_y = viewer(cams)[:, 1]
        self.assertLess(abs(np.median(cam_y) - 1.4), 0.03)
        v = viewer(cams)
        self.assertLess(np.hypot(v[0, 0], v[0, 2]), 0.01, "the first camera is the origin")
        return cfg

    def test_already_upright_frame(self):
        self.check(np.eye(3), 1.0)

    def test_colmap_style_flipped_frame(self):
        self.check(rot([1, 0, 0], 180), 0.37)

    def test_frame_tilted_25_degrees_and_turned(self):
        cfg = self.check(rot([1, 0, 0], 25) @ rot([0, 1, 0], 70), 2.5)
        self.assertGreater(cfg["tiltCorrectedDeg"], 20)

    def test_heavily_tilted_frame(self):
        self.check(rot([1, 1, 0.3], 140), 0.8)

    def test_euler_round_trip(self):
        for axis, deg in [([1, 0, 0], 180), ([0.3, 1, 0.2], 77), ([1, 1, 1], 200), ([0, 0, 1], 33)]:
            R = rot(axis, deg)
            self.assertTrue(np.allclose(mc.euler_xyz_to_rotation(mc.rotation_to_euler_xyz(R)), R, atol=1e-9))

    def test_the_old_flip_is_the_180_degree_x_rotation(self):
        self.assertTrue(np.allclose(mc.euler_xyz_to_rotation([180, 0, 0]), np.diag([1, -1, -1]), atol=1e-12))

    def check_leaning(self, pts_filter, key):
        cams, ups, fwds, pts, world_pts, _ = make_world(np.eye(3), 1.0)
        keep = pts_filter(world_pts)
        leaning = ups @ rot([1, 0, 0.4], 6).T                  # every image-up leans 6 degrees the same way
        cfg = mc.build_config(cams, leaning, fwds, pts[keep])
        R = mc.euler_xyz_to_rotation(cfg["rotation"])
        floor_y = (cfg["scale"] * pts @ R.T + np.array(cfg["offset"]))[np.isclose(world_pts[:, 1], 0)][:, 1]
        self.assertAlmostEqual(cfg[key], 6, delta=0.6)
        self.assertLess(floor_y.std(), 0.03, "the floor must be flat after levelling")
        self.assertLess(abs(np.median(floor_y)), 0.03)

    def test_walls_level_a_consistently_tilted_up_estimate(self):
        self.check_leaning(lambda w: np.ones(len(w), bool), "wallsLevelledDeg")

    def test_without_walls_the_floor_plane_levels_instead(self):
        self.check_leaning(lambda w: np.isclose(w[:, 1], 0) | np.isclose(w[:, 1], 0.75), "floorLevelledDeg")

    def test_dense_paper_on_the_walls_is_not_taken_for_the_floor(self):
        cams, ups, fwds, pts, world_pts, _ = make_world(np.eye(3), 1.0)
        rng = np.random.default_rng(5)
        paper = np.c_[rng.uniform(0, 6, 40000), rng.uniform(1.0, 1.35, 40000), rng.choice([0.0, 4.0], 40000)]
        cfg = mc.build_config(cams, ups, fwds, np.concatenate([pts, paper]))
        R = mc.euler_xyz_to_rotation(cfg["rotation"])
        floor_y = (cfg["scale"] * pts @ R.T + np.array(cfg["offset"]))[np.isclose(world_pts[:, 1], 0)][:, 1]
        self.assertLess(abs(np.median(floor_y)), 0.03)
        self.assertAlmostEqual(cfg["scale"], 1.0, delta=0.03)

    def test_too_few_points_below_the_cameras_is_an_error(self):
        cams, ups, fwds, pts, *_ = make_world(np.eye(3), 1.0)
        with self.assertRaises(SystemExit):
            mc.build_config(cams, ups, fwds, pts[pts[:, 1] > 1.6])


if __name__ == "__main__":
    unittest.main()
