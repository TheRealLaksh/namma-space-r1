"""Drop camera poses that structure-from-motion placed wrongly, before anything is trained on them.

Usage: python pipeline/filter_poses.py <colmap_sparse_dir> [--report file.json] [--dry-run]

A wrongly placed camera makes training grow a second, floating copy of what it saw, and its rays carve holes in the
navigation grid. Frames are numbered in filming order and a walking phone moves smoothly, so two things give a bad pose
away: it sees almost none of the reconstructed points, or it sits far from the cameras filmed just before and after it.
The kept model is written back in place.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def local_speed(centres: np.ndarray, window: int = 5) -> np.ndarray:
    """For every camera, the median distance per frame to the cameras filmed up to `window` frames before and after."""
    n = len(centres)
    out = np.zeros(n)
    for i in range(n):
        j = np.arange(max(0, i - window), min(n, i + window + 1))
        j = j[j != i]
        if len(j):
            out[i] = np.median(np.linalg.norm(centres[j] - centres[i], axis=1) / np.abs(j - i))
    return out


def bad_cameras(centres: np.ndarray, observations: np.ndarray, jump_factor: float = 8.0,
                min_obs: int = 60, obs_fraction: float = 0.05, passes: int = 3) -> np.ndarray:
    """Boolean mask (filming order) of the cameras to drop. Repeated so a short run of bad frames is peeled away."""
    centres, observations = np.asarray(centres, float), np.asarray(observations, float)
    bad = observations < max(min_obs, obs_fraction * np.median(observations))
    for _ in range(passes):
        good = np.flatnonzero(~bad)
        if len(good) < 8:
            break
        speed = local_speed(centres[good])
        limit = jump_factor * max(np.median(speed), 1e-9)
        found = good[speed > limit]
        if not len(found):
            break
        bad[found] = True
    return bad


def filter_model(sparse_dir: Path, dry_run: bool = False) -> dict:
    """Removes the bad cameras from the COLMAP model in `sparse_dir` and returns what was done."""
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse_dir))
    images = sorted(rec.images.values(), key=lambda i: i.name)
    centres = np.array([i.projection_center() for i in images])
    observations = np.array([i.num_points3D for i in images])
    bad = bad_cameras(centres, observations)
    report = {"cameras_in": len(images), "cameras_dropped": int(bad.sum()), "dropped": [images[k].name for k in np.flatnonzero(bad)],
              "points_in": len(rec.points3D)}
    for k in np.flatnonzero(bad):
        rec.deregister_frame(images[k].frame_id)
    weak = [pid for pid, p in rec.points3D.items() if p.track.length() < 2]
    for pid in weak:
        rec.delete_point3D(pid)
    report["points_out"] = len(rec.points3D)
    if bad.any() and not dry_run:
        rec.write(str(sparse_dir))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    args = ap.parse_args()
    report = filter_model(args.sparse, args.dry_run)
    print(json.dumps({k: v for k, v in report.items() if k != "dropped"}))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
