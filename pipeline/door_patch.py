"""Swap only the two doorways of a model for the ones from the door training; everything else stays byte for byte.

Usage: python pipeline/door_patch.py cut   <door-trained.ply> <doors.json> <patch.ply>
       python pipeline/door_patch.py apply <model.ply> <doors.json> <patch.ply> <out.ply>

The boxes are in doors.json (door coordinates, see door_set.py). Both files are in raw training coordinates. Apply it
after clean_splat.py and open_doors.py: open_doors.py would empty the space in which the open leaf now stands.
"""
import json
import sys
from pathlib import Path

import numpy as np
from plyfile import PlyData, PlyElement

sys.path.insert(0, str(Path(__file__).parent))
from door_set import load_doors  # noqa: E402


def read(path):
    return PlyData.read(str(path))["vertex"].data


def inside(v, doors) -> np.ndarray:
    p = np.c_[v["x"], v["y"], v["z"]].astype(float)
    return np.any([d.box(p) for d in doors], axis=0)


def write(v, path) -> None:
    PlyData([PlyElement.describe(v, "vertex")], text=False).write(str(path))


if __name__ == "__main__":
    mode, model, doors = sys.argv[1], read(sys.argv[2]), load_doors(Path(sys.argv[3]))
    if mode == "cut":
        size = np.exp(np.max([model[f"scale_{k}"] for k in range(3)], axis=0))
        solid = 1 / (1 + np.exp(-model["opacity"].astype(float))) > 0.01
        hit = inside(model, doors) & solid & (size < 1.2 * np.linalg.norm(doors[0].right))
        write(model[hit], sys.argv[4])
        print(f"{hit.sum()} splats in the patch")
    else:
        patch, hit = read(sys.argv[4]), inside(model, doors)
        out = np.empty(len(model) - hit.sum() + len(patch), dtype=model.dtype)
        logits = model["opacity"].min() < 0                              # cleaned models may store plain opacity
        for name in model.dtype.names:
            new = patch[name] if name in patch.dtype.names else np.zeros(len(patch), model.dtype[name])
            out[name] = np.r_[model[name][~hit], new]
        if not logits:
            raise SystemExit("this model stores opacity as 0..1: the patch is in raw form, convert first")
        write(out, sys.argv[5])
        print(f"{hit.sum()} splats taken out, {len(patch)} put in, {len(out)} in all")
