"""Clear the thin slab where a door leaf stood shut, so that an opening filmed open reads as open.

Usage: python pipeline/open_doors.py <in.ply> <leaves.json> <solved_sparse> <out.ply> [--thick 0.05]

Training ignores the shut leaf (leaf_masks.py), but a faint smear of it can remain in the opening. The leaf's own
rectangle, `--thick` model units deep on both sides and a little smaller than the frame, is emptied. Only leaves listed as
opened in leaves.json are touched; the other leaf and the door frame stay.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap
from plyfile import PlyData, PlyElement

from leaf_masks import leaf_corners

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for name in ("ply", "leaves", "sparse", "out"):
    ap.add_argument(name, type=Path)
ap.add_argument("--thick", type=float, default=0.05)
ap.add_argument("--inset", type=float, default=0.05, help="share of the leaf left at its edges")
args = ap.parse_args()
rec = pycolmap.Reconstruction(str(args.sparse))
v = PlyData.read(str(args.ply))["vertex"].data
xyz = np.c_[v["x"], v["y"], v["z"]].astype(float)
gone = np.zeros(len(v), bool)
for leaf in json.loads(args.leaves.read_text())["leaves"]:
    q = leaf_corners(rec, leaf)
    origin, right, down = q[0], ((q[1] - q[0]) + (q[2] - q[3])) / 2, ((q[3] - q[0]) + (q[2] - q[1])) / 2
    normal = np.cross(right, down); normal /= np.linalg.norm(normal)
    d = xyz - q.mean(0)
    basis = np.c_[right, down, normal]
    u = np.linalg.solve(basis, d.T).T                                    # -0.5..0.5 across and down the leaf, units in depth
    hit = (np.abs(u[:, 0]) < 0.5 - args.inset) & (np.abs(u[:, 1]) < 0.5 - args.inset / 2) & (np.abs(u[:, 2]) < args.thick)
    print(f"{leaf['name']}: {hit.sum()} splats cleared")
    gone |= hit
PlyData([PlyElement.describe(v[~gone], "vertex")], text=False).write(str(args.out))
