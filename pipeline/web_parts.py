"""Split a cleaned model into a few web files under the host's 25 MiB limit, most visible splats first.

Usage: python pipeline/web_parts.py <final.ply> <stage dir> [--total 4350000] [--per-part 1450000]

Splats are ranked like clean_splat.py's budget (opacity times the two larger axes, so the faint and needle-thin go
last). Part 0 is `scene.ply` (the file the viewer loads first, the same 1.45 M splats as a one-file web copy), parts 1..n
are `scene_part1.ply`... ; ply_to_spz.mjs turns each into .spz and config.json gets `splatParts`, which the viewer
streams in as children of the first model. The splats themselves are not changed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from plyfile import PlyData, PlyElement


def ranked(v) -> np.ndarray:
    opacity = 1 / (1 + np.exp(-np.asarray(v["opacity"], float)))
    scale = np.exp(np.c_[v["scale_0"], v["scale_1"], v["scale_2"]].astype(float))
    weight = opacity * np.sort(scale, axis=1)[:, 1:].prod(axis=1)
    return np.argsort(weight)[::-1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path)
    ap.add_argument("stage", type=Path)
    ap.add_argument("--total", type=int, default=4_350_000)
    ap.add_argument("--per-part", type=int, default=1_450_000)
    args = ap.parse_args()
    v = PlyData.read(str(args.ply))["vertex"].data
    order = ranked(v)[: args.total]
    args.stage.mkdir(parents=True, exist_ok=True)
    names = []
    for k, start in enumerate(range(0, len(order), args.per_part)):
        name = "scene" if k == 0 else f"scene_part{k}"
        idx = np.sort(order[start:start + args.per_part])
        PlyData([PlyElement.describe(v[idx], "vertex")], text=False).write(str(args.stage / f"{name}.ply"))
        names.append(name)
        print(f"{name}: {len(idx)} splats")
    cfg_path = args.stage / "config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())
        cfg["splatParts"] = [f"assets/{n}.spz" for n in names[1:]]
        cfg["splatTotal"] = int(len(order))          # what the welcome screen reports: every file, not the first alone
        cfg_path.write_text(json.dumps(cfg, indent=1))
    print(f"{len(order)} of {len(v)} splats in {len(names)} files; splatParts written to {cfg_path}")


if __name__ == "__main__":
    main()
