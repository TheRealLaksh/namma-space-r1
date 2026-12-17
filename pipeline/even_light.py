"""Even out brightness and colour between training frames, measured on the solved points themselves.

Usage: python pipeline/even_light.py <undistorted_dataset> [--strength 1.0] [--report out.json]

A phone changes exposure and white balance while it films, so the same wall is grey in one frame and cream in another. A
static model answers with fog in front of the wall. Every solved point is seen in several frames: its colour is read in
each, and one gain per frame and colour channel is found that makes those readings agree best (log colour = frame gain +
point colour, robust alternating least squares). Frames are rewritten with their gain undone. Only these gains change the
pictures: no detail is added, and the raw videos and the extracted frames stay as they are.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np


def solve_gains(frame: np.ndarray, point: np.ndarray, value: np.ndarray, frames: int, points: int, rounds: int = 60,
                hold: float = 20.0) -> np.ndarray:
    """Log gain of every frame from readings value[k] of point[k] in frame[k]. `hold` readings' worth of weight pull each gain to 0."""
    gain, weight = np.zeros(frames), np.ones(len(value))
    for _ in range(rounds):
        total = np.bincount(point, weight, points)
        colour = np.bincount(point, weight * (value - gain[frame]), points) / np.maximum(total, 1e-9)
        left = value - colour[point]
        gain = np.bincount(frame, weight * left, frames) / (np.bincount(frame, weight, frames) + hold)
        rest = left - gain[frame]
        weight = 1.0 / (1.0 + (rest / 0.08) ** 2)                      # reflections and wrong matches count little
    return gain


def main() -> None:
    import pycolmap

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--limit", type=float, default=0.45, help="largest log gain applied")
    ap.add_argument("--report", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    rec = pycolmap.Reconstruction(str(args.dataset / "sparse/0"))
    images = sorted(rec.images.values(), key=lambda i: i.name)
    index = {p: k for k, p in enumerate(rec.points3D)}
    frame, point, value = [], [], []
    where = {k: [] for k in range(len(images))}                          # walking the tracks is much faster than every keypoint
    number = {i.image_id: k for k, i in enumerate(images)}
    keys = {i.image_id: np.array([p.xy for p in i.points2D]).reshape(-1, 2) for i in images}
    for p, j in index.items():
        for e in rec.points3D[p].track.elements:
            where[number[e.image_id]].append((j, *keys[e.image_id][e.point2D_idx]))

    def readings(k: int):
        if not where[k]:
            return None
        picture = cv2.blur(cv2.imread(str(args.dataset / "images" / images[k].name)), (7, 7))
        seen = np.array(where[k])
        x = np.clip(seen[:, 1].astype(int), 0, picture.shape[1] - 1)
        y = np.clip(seen[:, 2].astype(int), 0, picture.shape[0] - 1)
        colour = picture[y, x].astype(np.float32)
        ok = (colour.min(1) > 12) & (colour.max(1) < 243)
        return np.full(ok.sum(), k), seen[ok, 0].astype(int), np.log(colour[ok])

    with ThreadPoolExecutor(10) as pool:
        for found in pool.map(readings, range(len(images))):
            if found is not None:
                frame.append(found[0]); point.append(found[1]); value.append(found[2])
    frame, point, value = np.concatenate(frame), np.concatenate(point), np.concatenate(value)
    gains = np.stack([solve_gains(frame, point, value[:, c], len(images), len(index)) for c in range(3)], axis=1)
    gains -= np.median(gains, axis=0)

    def scatter(v: np.ndarray) -> float:
        n = np.maximum(np.bincount(point, minlength=len(index)), 1)
        return float(np.median(np.abs(v - (np.bincount(point, v, len(index)) / n)[point])))

    before = scatter(value.mean(1))
    after = scatter(value.mean(1) - gains.mean(1)[frame])
    result = {"frames": len(images), "readings": len(value), "colour_scatter_before_pct": round(100 * before, 2), "colour_scatter_after_pct": round(100 * after, 2),
              "brightness_gain_p5_p95": np.round(np.exp(np.percentile(gains.mean(1), [5, 95])), 3).tolist()}
    print(json.dumps(result))
    if args.report:
        args.report.write_text(json.dumps({**result, "gains_bgr": {i.name: np.round(g, 4).tolist() for i, g in zip(images, gains)}}))
    if args.dry_run:
        return

    def rewrite(job) -> None:
        image, g = job
        path = str(args.dataset / "images" / image.name)
        picture = cv2.imread(path).astype(np.float32) * np.exp(-g)[None, None]
        cv2.imwrite(path, np.clip(picture + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 97])

    with ThreadPoolExecutor(10) as pool:
        list(pool.map(rewrite, zip(images, np.clip(args.strength * gains, -args.limit, args.limit))))


if __name__ == "__main__":
    main()
