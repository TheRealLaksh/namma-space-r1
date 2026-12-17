"""Unit tests for pipeline/build_navgrid.py on a two-room test flat generated in code (stdlib unittest, no extra packages).

Run: .venv\Scripts\python.exe -m unittest discover -s test -p "test_navgrid.py" -v

The flat is built from thousands of tiny Gaussians so it behaves like a real splat: two rooms of 4 x 3 m joined by a
0.9 m doorway, plus a box-shaped piece of furniture. A person "walked" a loop through both rooms.
"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import build_navgrid as bn  # noqa: E402


def wall(x0, z0, x1, z1, height=2.4, step=0.025, dz=0.04):
    n = max(2, int(np.hypot(x1 - x0, z1 - z0) / step))
    t = np.linspace(0, 1, n)
    hs = np.arange(0.02, height, dz)
    pts = [(x0 + (x1 - x0) * a, h, z0 + (z1 - z0) * a) for a in t for h in hs]
    return np.array(pts)


def box(x0, z0, x1, z1, height, step=0.04):
    out = []
    for x in np.arange(x0, x1 + 1e-6, step):
        out += [(x, h, z) for z in (z0, z1) for h in np.arange(0.02, height, 0.04)]
    for z in np.arange(z0, z1 + 1e-6, step):
        out += [(x, h, z) for x in (x0, x1) for h in np.arange(0.02, height, 0.04)]
    for x in np.arange(x0, x1, step):
        for z in np.arange(z0, z1, step):
            out.append((x, height, z))
    return np.array(out)


def floor(x0, z0, x1, z1, step=0.06):
    return np.array([(x, 0.0, z) for x in np.arange(x0, x1, step) for z in np.arange(z0, z1, step)])


def make_flat(extra=None, door=(1.0, 1.9)):
    """Room A x 0..4, room B x 4.2..8.2, z 0..3; outer walls, a dividing wall at x = 4.1 with a door at z 1.0..1.9."""
    parts = [
        wall(0, 0, 8.3, 0), wall(0, 3, 8.3, 3), wall(0, 0, 0, 3), wall(8.3, 0, 8.3, 3),
        wall(4.1, 0, 4.1, door[0]), wall(4.1, door[1], 4.1, 3.0),
        box(1.0, 1.8, 1.8, 2.3, 0.5),                 # a table-sized obstacle in room A
        floor(0.1, 0.1, 8.2, 2.9),
    ]
    if extra is not None:
        parts.append(extra)
    pts = np.concatenate(parts)
    n = len(pts)
    cov = np.tile(np.eye(3) * 0.02 ** 2, (n, 1, 1))
    return {"mu": pts, "cov": cov, "alpha": np.full(n, 0.9)}


def walked_loop():
    path = [(0.6, 0.6), (3.4, 0.6), (3.4, 1.45), (5.0, 1.45), (7.6, 1.45), (7.6, 2.4), (5.0, 2.4), (3.6, 2.4), (3.6, 1.45), (0.6, 1.45), (0.6, 0.6)]
    pts = []
    for (x0, z0), (x1, z1) in zip(path[:-1], path[1:]):
        n = int(np.hypot(x1 - x0, z1 - z0) / 0.1)
        pts += [(x0 + (x1 - x0) * k / n, 1.4, z0 + (z1 - z0) * k / n) for k in range(n)]
    return np.array(pts)


def run(splat):
    cams = walked_loop()
    sparse = {"cams": cams, "rays": [], "pts": np.zeros((0, 3))}
    args = bn.make_parser().parse_args(["x.ply", "cfg.json", "nav.json"])
    return bn.build(splat, sparse, args)


class NavGridTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid, cls.layers, cls.stats = run(make_flat())

    def cell(self, x, z):
        return int((x - self.grid["x0"]) / self.grid["res"]), int((z - self.grid["z0"]) / self.grid["res"])

    def state(self, x, z):
        ix, iz = self.cell(x, z)
        return self.layers["state"][iz, ix]

    def nav(self, x, z):
        ix, iz = self.cell(x, z)
        return bool(self.layers["nav"][iz, ix])

    def test_walls_and_furniture_are_occupied(self):
        self.assertEqual(self.state(2.0, 0.0), bn.OCCUPIED)       # outer wall
        self.assertEqual(self.state(4.1, 0.5), bn.OCCUPIED)       # dividing wall
        self.assertEqual(self.state(1.4, 1.8), bn.OCCUPIED)       # table edge

    def test_open_floor_is_free_and_navigable(self):
        self.assertEqual(self.state(2.5, 1.0), bn.FREE)
        self.assertTrue(self.nav(2.5, 1.0))
        self.assertTrue(self.nav(6.0, 1.5))

    def test_doorway_joins_the_rooms(self):
        self.assertTrue(self.nav(4.1, 1.45), "the 0.9 m doorway must stay walkable for a 0.25 m radius agent")
        n, lab = cv2.connectedComponents(self.layers["nav"].astype(np.uint8), connectivity=8)
        ia, ib = self.cell(2.0, 1.0), self.cell(6.0, 1.5)
        self.assertEqual(lab[ia[1], ia[0]], lab[ib[1], ib[0]])
        self.assertNotEqual(lab[ia[1], ia[0]], 0)

    def test_agent_radius_keeps_cells_off_the_walls(self):
        self.assertFalse(self.nav(2.0, 0.08))                      # right next to the wall
        self.assertTrue(self.nav(2.0, 0.45))                       # a comfortable distance away

    def test_the_walked_path_is_never_an_obstacle(self):
        self.assertEqual(self.stats["walked_cells_flagged_occupied_pct"], 0.0)
        self.assertGreater(self.stats["walked_cells_navigable_pct"], 90.0)

    def test_a_floater_is_not_a_wall(self):
        lone = np.array([(2.6, 1.0, 1.0)])
        splat = make_flat(lone)
        grid, layers, _ = run(splat)
        ix, iz = int((2.6 - grid["x0"]) / grid["res"]), int((1.0 - grid["z0"]) / grid["res"])
        self.assertNotEqual(layers["state"][iz, ix], bn.OCCUPIED)

    def test_unobserved_space_stays_unknown(self):
        self.assertEqual(self.state(-0.9, 1.0) if self.cell(-0.9, 1.0)[0] >= 0 else bn.UNKNOWN, bn.UNKNOWN)

    def test_rooms_are_proposed_and_split_at_the_doorway(self):
        zones = self.layers["zones"]
        self.assertEqual(len(zones), 2, [z["name"] for z in zones])
        def zone_at(x, z):
            for zone in zones:
                poly = np.array(zone["polygon"], np.float32)
                if cv2.pointPolygonTest(poly, (float(x), float(z)), False) >= 0:
                    return zone["id"]
        self.assertNotEqual(zone_at(2.0, 1.0), zone_at(6.2, 1.5))
        self.assertIsNotNone(zone_at(2.0, 1.0))
        self.assertIsNotNone(zone_at(6.2, 1.5))

    def test_it_still_works_without_a_camera_path(self):
        args = bn.make_parser().parse_args(["x.ply", "cfg.json", "nav.json"])
        grid, layers, stats = bn.build(make_flat(), None, args)
        self.assertEqual(stats["slice_threshold"], 0.3)
        ix, iz = int((2.0 - grid["x0"]) / grid["res"]), int((0.0 - grid["z0"]) / grid["res"])
        self.assertEqual(layers["state"][iz, ix], bn.OCCUPIED)

    def test_a_fixed_threshold_skips_calibration(self):
        args = bn.make_parser().parse_args(["x.ply", "cfg.json", "nav.json", "--tau", "0.5"])
        cams = walked_loop()
        _, _, stats = bn.build(make_flat(), {"cams": cams, "rays": [], "pts": np.zeros((0, 3))}, args)
        self.assertEqual(stats["slice_threshold"], 0.5)

    def test_a_tight_doorway_the_camera_walked_through_stays_open(self):
        cams = walked_loop()
        sparse = {"cams": cams, "rays": [], "pts": np.zeros((0, 3))}
        args = bn.make_parser().parse_args(["x.ply", "cfg.json", "nav.json", "--radius", "0.6"])   # a very wide agent: clearance alone closes every door
        grid, layers, _ = bn.build(make_flat(), sparse, args)
        door_cell = (int((1.45 - grid["z0"]) / grid["res"]), int((4.1 - grid["x0"]) / grid["res"]))
        self.assertLess(layers["dist"][door_cell], 0.6, "the test only means something if clearance alone would close the door")
        self.assertTrue(layers["nav"][door_cell], "the cell the camera walked through the door stays walkable")
        n, lab = cv2.connectedComponents(layers["nav"].astype(np.uint8), connectivity=8)
        ia = (int((3.6 - grid["x0"]) / grid["res"]), int((1.45 - grid["z0"]) / grid["res"]))
        ib = (int((5.0 - grid["x0"]) / grid["res"]), int((1.45 - grid["z0"]) / grid["res"]))
        self.assertEqual(lab[ia[1], ia[0]], lab[ib[1], ib[0]])
        self.assertNotEqual(lab[ia[1], ia[0]], 0)

    def test_threshold_choice_separates_surfaces_from_proven_free_space(self):
        rng = np.random.default_rng(0)
        cov = np.zeros((8, 40, 40), np.float32)
        surface = np.zeros((40, 40), bool); free = np.zeros((40, 40), bool)
        surface[5, :] = True; free[20:30, :] = True
        cov[:, 5, :] = 0.5                                   # a wall: every slice covered at 0.5
        cov[:, 20:30, :] = rng.uniform(0, 0.1, (8, 10, 40))   # free space with faint noise
        cov[2:5, 22, 3] = 0.45                                # one floater in the free space
        tau, info = bn.choose_threshold(cov, 3, surface, free)
        self.assertGreaterEqual(tau, 0.12, "faint noise must stay below the threshold")
        self.assertLess(tau, 0.5, "a wall covered at 0.5 must stay above it")
        self.assertEqual(info["tpr"], 1.0)

    def test_the_calibration_method_is_recorded(self):
        args = bn.make_parser().parse_args(["x.ply", "cfg.json", "nav.json"])
        _, _, stats = bn.build(make_flat(), None, args)
        self.assertEqual(stats["threshold_calibration"]["method"], "fixed")

    def test_run_length_encoding_round_trips(self):
        a = self.layers["state"]
        text = bn.rle_encode(a)
        self.assertTrue(np.array_equal(bn.rle_decode(text, a.shape), a))

    def test_quaternion_rotation_matrix_is_orthonormal(self):
        q = np.array([[0.9, 0.1, -0.3, 0.2], [1, 0, 0, 0]])
        R = bn.quat_to_rot(q)
        for r in R:
            self.assertTrue(np.allclose(r @ r.T, np.eye(3), atol=1e-9))
        self.assertTrue(np.allclose(R[1], np.eye(3)))


if __name__ == "__main__":
    unittest.main()
