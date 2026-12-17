"""Unit tests for venues with steps (pipeline/floor_levels.py and the --levels option), on a small hall generated in code.

Run: .venv\\Scripts\\python.exe -m unittest discover -s test -p "test_floor_levels.py" -v

The hall runs along x: a lobby at 0 m, five 0.16 m steps up to a landing at 0.8 m, and beside the lobby a 0.9 m stage that
can only be reached by its own steps. The person walks lobby, steps, landing, back down, stage steps, stage.
"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import build_navgrid as bn  # noqa: E402
import floor_levels as fl  # noqa: E402
import remove_floaters as rf  # noqa: E402
from test_navgrid import wall  # noqa: E402

PHONE = 1.35
STAGE = 0.9


def ground(x, z):
    """Floor height: lobby x 0..4, steps x 4..5.5, landing x 5.5..8 (z 0..3). Stage z 3..6 for x 0..3, steps to it at x 3..4."""
    x, z = np.asarray(x, float), np.asarray(z, float)
    main = np.where(x < 4, 0.0, np.minimum(0.8, (np.floor((x - 4) / 0.3) + 1) * 0.16))
    side = np.where(x < 3, STAGE, np.clip((np.floor((4 - x) / 0.2) + 1) * 0.18, 0, STAGE))
    return np.where(z < 3, main, side)


def hall():
    step = 0.04
    X, Z = np.meshgrid(np.arange(0.05, 8, step), np.arange(0.05, 3, step))
    X2, Z2 = np.meshgrid(np.arange(0.05, 4, step), np.arange(3.0, 6, step))
    x, z = np.r_[X.ravel(), X2.ravel()], np.r_[Z.ravel(), Z2.ravel()]
    parts = [np.c_[x, ground(x, z), z], wall(0, 0, 8, 0, 3.2), wall(8, 0, 8, 3, 3.2), wall(4, 3, 8, 3, 3.2), wall(0, 0, 0, 6, 3.2),
             wall(0, 6, 4, 6, 3.2), wall(4, 3, 4, 4.4, 3.2), wall(4, 5.2, 4, 6, 3.2)]
    front = [(a, h, 3.0) for a in np.arange(0, 3.0, 0.03) for h in np.arange(0.02, STAGE, 0.04)]      # the face of the stage
    pts = np.concatenate(parts + [np.array(front)])
    return {"mu": pts, "cov": np.tile(np.eye(3) * 0.02 ** 2, (len(pts), 1, 1)), "alpha": np.full(len(pts), 0.9)}


def walk(corners, bob=0.02):
    pts = []
    for (x0, z0), (x1, z1) in zip(corners[:-1], corners[1:]):
        n = max(1, int(np.hypot(x1 - x0, z1 - z0) / 0.1))
        pts += [(x0 + (x1 - x0) * k / n, z0 + (z1 - z0) * k / n) for k in range(n)]
    p = np.array(pts)
    rise = ground(p[:, 0], p[:, 1])
    rise = np.convolve(np.pad(rise, 2, mode="edge"), np.ones(5) / 5, mode="valid")                    # a body rises smoothly
    return np.c_[p[:, 0], rise + PHONE + bob * np.sin(np.arange(len(p))), p[:, 1]]


MAIN = [(0.6, 0.8), (7.4, 0.8), (7.4, 2.2), (0.6, 2.2), (0.6, 0.8)]
UP_TO_STAGE = [(3.5, 2.2), (3.5, 2.8), (3.8, 3.2), (3.8, 4.5), (2.6, 4.5), (0.6, 4.5), (0.6, 5.4), (2.6, 5.4), (2.6, 4.5)]


class LevelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splat = hall()
        cls.cams = walk(MAIN)
        args = bn.make_parser().parse_args(["x.ply", "c.json", "n.json", "--levels"])
        cls.grid, cls.layers, cls.stats = bn.build(cls.splat, {"cams": cls.cams, "rays": [], "pts": np.zeros((0, 3))}, args)

    def at(self, name, x, z):
        return self.layers[name][int((z - self.grid["z0"]) / 0.05), int((x - self.grid["x0"]) / 0.05)]

    def test_the_carrying_height_is_measured(self):
        self.assertTrue(self.stats["levels"]["phone_height_measured"])
        self.assertAlmostEqual(self.stats["levels"]["phone_height_m"], PHONE, delta=0.05)

    def test_each_level_gets_its_own_height(self):
        self.assertAlmostEqual(self.at("floor", 2.0, 1.5), 0.0, delta=0.06)
        self.assertAlmostEqual(self.at("floor", 6.5, 1.5), 0.8, delta=0.06)
        self.assertAlmostEqual(self.at("floor", 4.75, 0.8), ground(4.75, 0.8), delta=0.17)        # within one step

    def test_the_steps_join_the_two_levels(self):
        _, lab = cv2.connectedComponents(self.layers["nav"].astype(np.uint8), connectivity=4)
        cell = lambda x, z: lab[int((z - self.grid["z0"]) / 0.05), int((x - self.grid["x0"]) / 0.05)]
        self.assertNotEqual(cell(2.0, 1.5), 0)
        self.assertEqual(cell(2.0, 1.5), cell(6.5, 1.5))

    def test_the_steps_are_walkable_across_their_width(self):
        for z in (0.6, 1.1, 1.5, 1.9, 2.4):
            self.assertTrue(self.at("nav", 4.75, z), f"step at z = {z}")

    def test_the_old_flat_map_could_not_do_this(self):
        args = bn.make_parser().parse_args(["x.ply", "c.json", "n.json"])
        _, layers, _ = bn.build(self.splat, {"cams": self.cams, "rays": [], "pts": np.zeros((0, 3))}, args)
        ok = layers["nav"][int((1.5 - self.grid["z0"]) / 0.05), int((6.5 - self.grid["x0"]) / 0.05)]
        self.assertFalse(ok, "if a flat map handled the landing, --levels would not be needed")

    def test_a_stage_edge_is_blocked_but_its_steps_are_not(self):
        cams = np.concatenate([self.cams, walk(UP_TO_STAGE)])
        args = bn.make_parser().parse_args(["x.ply", "c.json", "n.json", "--levels"])
        grid, layers, stats = bn.build(self.splat, {"cams": cams, "rays": [], "pts": np.zeros((0, 3))}, args)
        i = lambda x, z: (int((z - grid["z0"]) / 0.05), int((x - grid["x0"]) / 0.05))
        self.assertAlmostEqual(layers["floor"][i(1.5, 4.5)], STAGE, delta=0.06)
        self.assertAlmostEqual(layers["floor"][i(1.5, 3.4)], STAGE, delta=0.06)                  # the edge is where the stage ends
        self.assertAlmostEqual(layers["floor"][i(1.5, 2.7)], 0.0, delta=0.06)
        self.assertFalse(layers["nav"][i(1.5, 3.0)])
        _, lab = cv2.connectedComponents(layers["nav"].astype(np.uint8), connectivity=8)
        self.assertEqual(lab[i(1.5, 4.5)], lab[i(1.5, 1.5)], "the stage is reached by its steps")
        self.assertNotEqual(lab[i(1.5, 4.5)], 0)
        strip = layers["nav"][i(0.5, 2.95)[0]:i(0.5, 3.05)[0] + 1, i(0.5, 3)[1]:i(2.7, 3)[1]]
        self.assertFalse(strip.any(), "nobody walks off the front of the stage")

    def test_heights_are_written_and_read_back(self):
        import json, tempfile
        with tempfile.TemporaryDirectory() as d:
            args = bn.make_parser().parse_args(["x.ply", "c.json", "n.json", "--levels"])
            bn.save_json(Path(d) / "nav.json", self.grid, self.layers, self.stats, args, self.cams)
            out = json.loads((Path(d) / "nav.json").read_text())
        cells = [(int(v), int(n)) for v, n in (t.split(":") for t in out["floorCm"].split())]
        self.assertEqual(sum(n for _, n in cells), self.grid["w"] * self.grid["h"])
        back = np.concatenate([np.full(n, v) for v, n in cells]).reshape(self.layers["floor"].shape) / 100
        self.assertLess(np.abs(back - self.layers["floor"]).max(), 0.006)

    def test_a_flat_map_has_no_heights(self):
        import json, tempfile
        args = bn.make_parser().parse_args(["x.ply", "c.json", "n.json"])
        grid, layers, stats = bn.build(self.splat, {"cams": self.cams, "rays": [], "pts": np.zeros((0, 3))}, args)
        with tempfile.TemporaryDirectory() as d:
            bn.save_json(Path(d) / "nav.json", grid, layers, stats, args, self.cams)
            self.assertNotIn("floorCm", json.loads((Path(d) / "nav.json").read_text()))


class CleanerTest(unittest.TestCase):
    """remove_floaters must not delete the raised floor the person stood on."""

    def setUp(self):
        self.cams = walk(MAIN)
        self.floor, _ = fl.path_floor(self.cams, hall()["mu"])

    def test_the_raised_floor_survives_and_what_hangs_above_it_goes(self):
        floor_under_path = np.array([[6.5, 0.8, 0.8], [2.0, 0.0, 0.8]])
        in_the_way = np.array([[6.5, 1.9, 0.8], [2.0, 1.0, 0.8]])
        flat = rf.walked_through(floor_under_path, self.cams)
        self.assertTrue(flat[0], "this is the fault being fixed: the flat rule deletes the landing")
        self.assertFalse(rf.walked_through(floor_under_path, self.cams, floor=self.floor).any())
        self.assertTrue(rf.walked_through(in_the_way, self.cams, floor=self.floor).all())

    def test_the_steps_survive(self):
        x = np.arange(4.02, 5.5, 0.03)
        steps = np.c_[x, ground(x, np.full(len(x), 0.8)), np.full(len(x), 0.8)]
        self.assertFalse(rf.walked_through(steps, self.cams, floor=self.floor).any())


class PathTest(unittest.TestCase):
    def test_lowering_the_phone_is_not_a_hole_in_the_floor(self):
        cams = walk([(0.6, 0.8), (3.6, 0.8), (0.6, 1.4), (3.6, 1.4)])
        cams[20:32, 1] -= 0.6                                       # crouching to film something
        cams[55:63, 1] += 0.35                                      # reaching up
        for points in (hall()["mu"], np.zeros((0, 3))):             # with the floor visible, and without any help from it
            floor, info = fl.path_floor(cams, points, fallback_height=PHONE)
            self.assertLess(np.abs(floor).max(), 0.1)

    def test_steps_are_followed_up_and_down(self):
        cams = walk(MAIN)
        floor, _ = fl.path_floor(cams, hall()["mu"])
        self.assertLess(np.percentile(np.abs(floor - ground(cams[:, 0], cams[:, 2])), 95), 0.17)

    def test_a_jump_between_clips_is_not_joined(self):
        cams = np.array([[0, 1.4, 0], [0.5, 1.4, 0], [5, 2.4, 0], [5.5, 2.4, 0]], float)
        self.assertEqual([len(r) for r in fl.split_runs(cams)], [2, 2])
        path = fl.dense_path(cams, cams[:, 1] - 1.4, 0.05)
        self.assertFalse(((path[:, 0] > 0.6) & (path[:, 0] < 4.9)).any())

    def test_without_a_visible_floor_the_usual_height_is_assumed(self):
        floor, info = fl.path_floor(walk(MAIN), np.zeros((0, 3)))
        self.assertFalse(info["phone_height_measured"])
        self.assertEqual(info["phone_height_m"], 1.4)


if __name__ == "__main__":
    unittest.main()
