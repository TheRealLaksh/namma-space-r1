"""Remove camera stretches that jump away from the walk, and points that do not fit, from a joined model.

Usage: python pipeline/drop_strays.py <sparse_in> <frame_times.json> <sparse_out> [--speed 0.9] [--exclude R01:115-193.6 ...]

A phone carried through a building moves continuously. For each clip the best chain of cameras is kept in which
every step could be walked in the time between the two frames; short stretches beside that chain are removed. `--speed` is in model
units per second.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap


def on_the_walk(t: np.ndarray, c: np.ndarray, speed: float, slack: float = 0.2, longest_gap: float = 4.0, jump: int = 15) -> np.ndarray:
    """Mask of the best chain of cameras (times ascending): one point per camera, minus `jump` points per impossible step.

    A short stray stretch costs two jumps (out and back) and is left out; a long real stretch after one break stays.
    Time spent unseen buys distance only up to `longest_gap` seconds."""
    n = len(t)
    length, previous = np.ones(n, int), np.full(n, -1)
    for i in range(1, n):
        reach = speed * np.minimum(t[i] - t[:i], longest_gap) + slack
        score = length[:i] - jump * (np.linalg.norm(c[:i] - c[i], axis=1) > reach)
        j = int(np.flatnonzero(score == score.max())[-1])                   # on a tie the most recent camera
        if score[j] > 0:
            length[i], previous[i] = score[j] + 1, j
    mask, i = np.zeros(n, bool), int(np.argmax(length))
    while i >= 0:
        mask[i], i = True, previous[i]
    return mask


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("times", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--speed", type=float, default=0.9)
    ap.add_argument("--max-error", type=float, default=3.0, help="pixels")
    ap.add_argument("--exclude", nargs="*", default=[], help="stretches known to be misplaced, as clip:from-to in seconds")
    args = ap.parse_args()
    rec = pycolmap.Reconstruction(str(args.sparse))
    times = json.loads(args.times.read_text())
    for spec in args.exclude:
        name, span = spec.rsplit(":", 1)
        low, high = map(float, span.split("-"))
        out = [i for i in rec.images.values() if times[i.name][0].startswith(name) and low <= times[i.name][1] <= high and i.has_pose]
        for image in out:
            rec.deregister_frame(image.frame_id)
        print(f"excluded {len(out)} cameras: {spec}")
    clips: dict = {}
    for image in (i for i in rec.images.values() if i.has_pose):
        clip, t = times[image.name]
        clips.setdefault(clip, []).append((t, image.image_id))
    for clip, rows in sorted(clips.items()):
        rows.sort()
        ids = [i for _, i in rows]
        keep = on_the_walk(np.array([t for t, _ in rows]), np.array([rec.images[i].projection_center() for i in ids]), args.speed)
        gone = [(round(t), i) for (t, i), k in zip(rows, keep) if not k]
        print(f"{clip}: kept {keep.sum()} of {len(keep)}; dropped at seconds {sorted({t for t, _ in gone})}")
        for _, i in gone:
            rec.deregister_frame(rec.images[i].frame_id)
    centres = np.array([i.projection_center() for i in rec.images.values() if i.has_pose])
    middle = np.median(centres, axis=0)
    size = np.linalg.norm(centres - middle, axis=1).max()
    bad = [k for k, p in rec.points3D.items() if not np.isfinite(p.xyz).all() or not p.error < args.max_error or p.track.length() < 2
           or np.linalg.norm(p.xyz - middle) > 6 * size]
    for k in bad:
        rec.delete_point3D(k)
    args.out.mkdir(parents=True, exist_ok=True)
    rec.write(str(args.out))
    print(f"{rec.num_reg_images()} cameras, {len(rec.points3D)} points ({len(bad)} removed), error {rec.compute_mean_reprojection_error():.2f} px")


if __name__ == "__main__":
    main()
