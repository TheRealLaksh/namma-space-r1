"""Samples the real camera-solve points of the venue for the landing page's point-cloud canvas.

Reads COLMAP points3D (default data/venue3/joined3/final), moves them into the viewer's world with the staged
config.json (rotation, scale, offset: metres, y up, lowest floor at y=0; checked against nav.json's walked path),
keeps well-seen points inside the walking box, drops the ceiling (above --top m) so the seats and floor show from above,
and writes demo/landing/media/points.bin: N x int16 xyz in centimetres, then N x uint8 rgb; plus cams.bin, the solved
camera centres in the same units, in filming order. Nothing is made up.

Usage: .venv/Scripts/python.exe scripts/landing_points.py [--sparse DIR] [--config FILE] [--count 60000]
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pycolmap


def euler_xyz(deg):
    """three.js Euler order XYZ as a matrix (Rx @ Ry @ Rz)."""
    x, y, z = (math.radians(v) for v in deg)
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rx @ ry @ rz


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sparse", default="data/venue3/joined3/final")
    ap.add_argument("--config", default="data/venue3/site5w/assets/config.json")
    ap.add_argument("--out", default="demo/landing/media/points.bin")
    ap.add_argument("--count", type=int, default=60000)
    ap.add_argument("--top", type=float, default=3.0, help="drop points higher than this (m above the lowest floor)")
    ap.add_argument("--max-error", type=float, default=1.5)
    a = ap.parse_args()

    rec = pycolmap.Reconstruction(a.sparse)
    cfg = json.loads(Path(a.config).read_text())
    rot, scale, off = euler_xyz(cfg["rotation"]), cfg["scale"], np.array(cfg["offset"])
    ids = list(rec.points3D.keys())
    xyz = np.array([rec.points3D[i].xyz for i in ids])
    rgb = np.array([rec.points3D[i].color for i in ids], dtype=np.uint8)
    err = np.array([rec.points3D[i].error for i in ids])
    seen = np.array([rec.points3D[i].track.length() for i in ids])
    w = (rot @ (scale * xyz.T)).T + off

    x0, x1, z0, z1 = cfg["bounds"]
    keep = (err < a.max_error) & (seen >= 3) & (w[:, 0] > x0) & (w[:, 0] < x1) & (w[:, 2] > z0) & (w[:, 2] < z1) \
        & (w[:, 1] > -0.6) & (w[:, 1] < a.top)
    idx = np.flatnonzero(keep)
    rng = np.random.default_rng(17)
    if len(idx) > a.count:
        idx = rng.choice(idx, a.count, replace=False)
    cm = np.round(w[idx] * 100).astype(np.int16)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(cm.tobytes() + rgb[idx].tobytes())
    order = sorted(rec.images.values(), key=lambda im: im.name)
    cams = (rot @ (scale * np.array([im.projection_center() for im in order]).T)).T + off
    (out.parent / "cams.bin").write_bytes(np.round(cams * 100).astype(np.int16).tobytes())
    print(f"{out.parent / 'cams.bin'}: {len(cams)} camera centres")
    print(f"{out}: {len(idx)} of {len(ids)} points ({keep.sum()} passed the filters), {out.stat().st_size} bytes; "
          f"x {w[idx,0].min():.1f}..{w[idx,0].max():.1f} m, z {w[idx,2].min():.1f}..{w[idx,2].max():.1f} m")


if __name__ == "__main__":
    main()
