"""Cut the moving leaf of each hall door out of a model, so the viewer can swing it on its hinge.

Usage: python pipeline/split_door_leaves.py <scene.ply> <doors.json> <out dir> [--depth 0.12] [--names door_a,door_b]

doors.json is docs/doors_venue3.json: per door the corners of the moving leaf when shut (top hinge, top free, bottom free,
bottom hinge), solved from the leaf corners marked in docs/leaves_venue3.json with the cameras of data/venue3/joined3/final,
in raw training coordinates (the same frame as the .ply), plus `hall_eye` (a point on the hall side) and `angle` (how
far the leaf stood open in the footage, degrees). The leaf turns about its hinge edge away from the hall, as filmed.

Writes into <out dir>:
  scene.ply             the model without the leaves
  <name>_leaf.ply       one per door: the splats of the leaf (both faces, edges and bar handles: --depth leaf widths
                        on each side of its plane)
  doors.json            for the viewer: leaf file, hinge point and axis, opening angle, doorway centre and the
                        landing-side normal, all in raw coordinates (the viewer applies config.json's transform)
Run it on the cleaned model that goes to ply_to_spz.mjs (raw coordinates); scripts/stage_quick.sh does it with --leaves.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from plyfile import PlyData, PlyElement

sys.path.insert(0, str(Path(__file__).resolve().parent))
from door_set import load_doors  # noqa: E402


def leaf_hits(door, xyz: np.ndarray, depth: float) -> np.ndarray:
    """Splats on the leaf: across 0..1 from the hinge, down 0..1 from the top, within `depth` leaf widths of its plane."""
    u = door.local(xyz)
    return (u[:, 0] > 0.012) & (u[:, 0] < 0.99) & (u[:, 1] > 0.004) & (u[:, 1] < 0.992) & (np.abs(u[:, 2]) < depth)


def air_hits(door, xyz: np.ndarray, depth: float, front: float, back: float = 2.6) -> np.ndarray:
    """Splats in air that only a shut door can hide: in front of the leaf on the hall side (depth..front leaf widths, the
    smudge left where the doorway was once trained see-through) and in the quarter cylinder the leaf sweeps on the landing
    side (nothing stands where a door swings). Floor and frame stay: rows near the floor line and the edges are skipped."""
    u = door.local(xyz)
    rows = (u[:, 1] > 0.004) & (u[:, 1] < 0.985)
    hall = rows & (u[:, 0] > 0.012) & (u[:, 0] < 1.985)       # both leaves: the fixed one carries the smudge too
    hall = hall & (u[:, 2] < -depth) & (u[:, 2] > -front)
    reach, angle = np.hypot(u[:, 0], u[:, 2]), np.degrees(np.arctan2(u[:, 2], u[:, 0]))
    swing = rows & (u[:, 2] > depth) & (reach < 1.03) & (u[:, 0] > -0.35)
    # the leaf as it stood propped open (95-107 degrees) was baked into older builds just past the free edge's circle
    swing |= rows & (u[:, 2] > depth) & (reach < 1.8) & (angle > 60) & (angle < 125)
    # the landing-side alcove straight behind the doorway is empty too; old see-through training left a faint door there
    alcove = rows & (u[:, 0] > 0.012) & (u[:, 0] < 1.985) & (u[:, 2] > depth) & (u[:, 2] < back)
    return hall | swing | alcove


def fog_hits(door, xyz: np.ndarray, size: np.ndarray, big: float = 0.2, reach: float = 2.0) -> np.ndarray:
    """Big soft splats (wider than `big` leaf widths) whose bell reaches the moving leaf: the trainer painted part of the
    door's colour into hall fog, so with the leaf swung away a door-coloured ghost stayed in the doorway."""
    w = np.linalg.norm(door.right)
    u, s = door.local(xyz), size / w
    dx = np.clip(u[:, 0], 0, 1) - u[:, 0]
    dy = (np.clip(u[:, 1], 0, 1) - u[:, 1]) * np.linalg.norm(door.down) / w
    dist = np.sqrt(dx ** 2 + dy ** 2 + u[:, 2] ** 2)
    return (s > big) & (dist < reach * s) & (dist < 6)


def solid(v, power: float):
    """A door is opaque: each leaf splat's opacity a becomes 1 - (1 - a) ** power (logit or plain 0..1 kept as stored)."""
    v = v.copy()
    op = v["opacity"].astype(np.float64)
    logits = op.min() < 0 or op.max() > 1
    a = 1 / (1 + np.exp(-op)) if logits else op
    a = np.clip(1 - (1 - a) ** power, 1e-4, 0.9999)
    v["opacity"] = (np.log(a / (1 - a)) if logits else a).astype(v.dtype["opacity"])
    return v


def hinge_of(door) -> dict:
    q = np.array(door.spec["corners"], float)
    axis = q[3] - q[0]
    axis /= np.linalg.norm(axis)
    right, out = door.right / np.linalg.norm(door.right), door.out / np.linalg.norm(door.out)
    if np.cross(right, out) @ axis < 0:                    # turning +angle about the axis swings the free edge to the landing
        axis = -axis
    centre = q.mean(0)
    return {"hinge": q[0].tolist(), "axis": axis.tolist(), "centre": centre.tolist(), "out": out.tolist(),
            "floor": ((q[2] + q[3]) / 2).tolist(), "width": float(np.linalg.norm(door.right)),
            "height": float(np.linalg.norm(door.down)), "open_deg": float(door.spec.get("angle", 90))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path)
    ap.add_argument("doors", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--depth", type=float, default=0.12, help="leaf widths on each side of the leaf plane (0.12 = about 8 cm)")
    ap.add_argument("--front", type=float, default=1.7,
                    help="clear air in front of the shut leaf on the hall side up to this many leaf widths (0 = off)")
    ap.add_argument("--keep-swing-air", action="store_true", help="do not clear the space the leaf sweeps")
    ap.add_argument("--fog", type=float, default=0.2, help="drop splats wider than this many leaf widths that reach the leaf (0 = off)")
    ap.add_argument("--solid", type=float, default=3.0, help="make the leaf opaque: opacity a -> 1-(1-a)^solid (1 = as trained)")
    ap.add_argument("--names", default="door_a,door_b", help="file names, in the order of doors.json")
    args = ap.parse_args()
    v = PlyData.read(str(args.ply))["vertex"].data
    xyz = np.c_[v["x"], v["y"], v["z"]].astype(float)
    args.out.mkdir(parents=True, exist_ok=True)
    taken = np.zeros(len(v), bool)
    size = np.exp(np.max([v[f"scale_{k}"] for k in range(3)], axis=0).astype(float))
    meta = []
    for door, name in zip(load_doors(args.doors), args.names.split(",")):
        hit = leaf_hits(door, xyz, args.depth) & ~taken
        taken |= hit
        air = air_hits(door, xyz, args.depth, args.front) & ~taken
        if args.keep_swing_air:
            air &= door.local(xyz)[:, 2] < 0
        if args.front <= 0:
            air &= door.local(xyz)[:, 2] > 0
        taken |= air
        print(f"{door.spec['name']}: {air.sum()} splats of air cleared in front of the leaf and in its swing")
        if args.fog > 0:
            fog = fog_hits(door, xyz, size, args.fog) & ~taken
            taken |= fog
            print(f"{door.spec['name']}: {fog.sum()} big soft splats that carried the door's colour dropped")
        leaf = solid(v[hit], args.solid) if args.solid != 1 else v[hit]
        PlyData([PlyElement.describe(leaf, "vertex")], text=False).write(str(args.out / f"{name}_leaf.ply"))
        meta.append({"name": door.spec["name"], "leaf": f"{name}_leaf.spz", "splats": int(hit.sum()), **hinge_of(door)})
        print(f"{door.spec['name']}: {hit.sum()} splats in the leaf")
    PlyData([PlyElement.describe(v[~taken], "vertex")], text=False).write(str(args.out / "scene.ply"))
    (args.out / "doors.json").write_text(json.dumps({"note": "raw training coordinates; see pipeline/split_door_leaves.py",
                                                     "doors": meta}, indent=1))
    print(f"{(~taken).sum()} splats left in the scene")


if __name__ == "__main__":
    main()
