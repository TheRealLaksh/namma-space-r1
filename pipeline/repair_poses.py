"""Repair a structure-from-motion model: remove wrongly placed cameras, then try to place them again properly.

Usage: python pipeline/repair_poses.py <sparse_dir> <database.db> <images_dir> [--colmap colmap.exe] [--report file.json]

The global solver can put a weakly connected stretch of a walk (for example frames that look straight down at a plain
floor) at the wrong height, which would grow a second, ghost floor in the 3D model. Two checks find bad cameras: the ones
filter_poses.py describes (almost no points, or far from their neighbours in time), and cameras raised more than
`--max-rise` of the usual camera height above the floor, which a handheld walk does not do. Those cameras are removed,
registered again against the remaining points (COLMAP image_registrator), new points are triangulated and everything is
bundle adjusted. Cameras that still fail the checks are then dropped for good. The model is rewritten in place.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filter_poses  # noqa: E402
import make_config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def raised_cameras(heights: np.ndarray, floor: float, usual: float, max_rise: float = 0.3) -> np.ndarray:
    """Mask of cameras more than `max_rise` x (usual camera height above the floor) higher than the usual height."""
    return (np.asarray(heights) - usual) > max_rise * (usual - floor)


def jumped_cameras(centres: np.ndarray, up: np.ndarray, unit: float, max_jump: float = 0.3, longest: int = 60) -> np.ndarray:
    """Mask of short stretches that jump straight up or down and later jump back, for venues with steps (`--levels`).

    There a camera may well be metres above another one, so height alone proves nothing. Climbing is gradual and moves
    forward; a misplaced stretch changes height by more than `max_jump` x `unit` (the usual camera height) from one
    frame to the next while hardly moving sideways. A stretch longer than `longest` frames, or one that never comes
    back, is left alone."""
    heights = centres @ up
    flat = centres - np.outer(heights, up)
    dh, move = np.diff(heights), np.linalg.norm(np.diff(flat, axis=0), axis=1)
    jumps = np.flatnonzero((np.abs(dh) > max_jump * unit) & (np.abs(dh) > move))
    bad = np.zeros(len(centres), bool)
    k = 0
    while k + 1 < len(jumps):
        a, b = jumps[k], jumps[k + 1]
        if b - a <= longest and abs(dh[a] + dh[b]) < 0.5 * abs(dh[a]):       # out and back by about the same amount
            bad[a + 1:b + 1] = True
            k += 2
        else:
            k += 1
    return bad


def suspects(rec, max_rise: float, levels: bool = False) -> tuple[list, np.ndarray, dict]:
    """(images in filming order, bad mask, counts by reason)."""
    images = sorted(rec.images.values(), key=lambda i: i.name)
    centres = np.array([i.projection_center() for i in images])
    observations = np.array([i.num_points3D for i in images])
    far = filter_poses.bad_cameras(centres, observations)
    ups = np.array([i.cam_from_world().rotation.matrix().T @ np.array([0.0, -1.0, 0.0]) for i in images])
    points = np.array([p.xyz for p in rec.points3D.values() if p.track.length() >= 3 and p.error < 2.0])
    frame = make_config.floor_frame(points, centres[~far], ups[~far])
    if levels:
        high = np.zeros(len(centres), bool)
        near = np.flatnonzero(~far)
        high[near] = jumped_cameras(centres[near], frame["up"], frame["cam_level"] - frame["floor"], max_rise)
    else:
        high = raised_cameras(centres @ frame["up"], frame["floor"], frame["cam_level"], max_rise)
    return images, far | high, {"weak_or_isolated": int(far.sum()), "raised": int((high & ~far).sum())}


def remove(rec, images: list, bad: np.ndarray) -> None:
    for k in np.flatnonzero(bad):
        rec.deregister_frame(images[k].frame_id)
    for pid in [pid for pid, p in rec.points3D.items() if p.track.length() < 2]:
        rec.delete_point3D(pid)


def repair(sparse: Path, database: Path, frames: Path, colmap: Path, max_rise: float = 0.3, levels: bool = False) -> dict:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse))
    images, bad, reasons = suspects(rec, max_rise, levels)
    report = {"cameras_in": len(images), "first_pass": reasons, "removed_first_pass": int(bad.sum())}
    if bad.any():
        remove(rec, images, bad)
        with tempfile.TemporaryDirectory(dir=sparse.parent) as tmp:
            stages = [Path(tmp) / n for n in ("clean", "registered", "triangulated", "adjusted")]
            for s in stages:
                s.mkdir()
            clean, registered, triangulated, adjusted = stages
            rec.write(str(clean))
            run = lambda *a: subprocess.run([str(colmap), *map(str, a)], check=True, capture_output=True)
            run("image_registrator", "--database_path", database, "--input_path", clean, "--output_path", registered)
            run("point_triangulator", "--database_path", database, "--image_path", frames, "--input_path", registered,
                "--output_path", triangulated, "--clear_points", 0)
            run("bundle_adjuster", "--input_path", triangulated, "--output_path", adjusted)
            run("color_extractor", "--image_path", frames, "--input_path", adjusted, "--output_path", adjusted)
            rec = pycolmap.Reconstruction(str(adjusted))
        report["cameras_after_reregistration"] = rec.num_reg_images()
        images, bad, reasons = suspects(rec, max_rise, levels)
        report["second_pass"] = reasons
        remove(rec, images, bad)
    report["cameras_out"] = rec.num_reg_images()
    report["points_out"] = len(rec.points3D)
    shutil.rmtree(sparse, ignore_errors=True)
    sparse.mkdir(parents=True)
    rec.write(str(sparse))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("database", type=Path)
    ap.add_argument("images", type=Path)
    ap.add_argument("--colmap", type=Path, default=ROOT / "tools" / "colmap" / "app" / "bin" / "colmap.exe")
    ap.add_argument("--max-rise", type=float, default=0.3)
    ap.add_argument("--levels", action="store_true", help="the venue has steps or a stage: being high up is normal, only sudden jumps are wrong")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()
    report = repair(args.sparse, args.database, args.images, args.colmap, args.max_rise, args.levels)
    print(json.dumps(report))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
