"""Places from video frames: mark an object on a frame, get its 3D position in the viewer's coordinates.

Usage: python scripts/pois_from_frames.py <picks.json> <sparse_dir> <config.json> <out pois.json> [--zones zones.json]

picks.json: {"venue": "...", "pois": [{"id", "name", "category", "aliases": [], "description",
                                      "frame": "frame_00012.jpg", "pixel": [u, v], "radius": 40}]}
Pixels refer to the undistorted frames in brush_dataset/images, the ones the sparse model describes. The position is the
point on the ray through the pixel at the median depth of the structure-from-motion points seen near it, so it sits on the
object's surface even where the splat is soft. Positions that cannot be supported by at least `--min-points` points are
reported instead of being guessed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from build_navgrid import frame_transform  # noqa: E402


def lift(pixel: np.ndarray, points_px: np.ndarray, depths: np.ndarray, radius: float, min_points: int) -> tuple[float | None, int]:
    """Depth (camera z) to place a pixel at: the median depth of the observations within `radius` pixels, widening the
    window once if there are too few. Returns (depth or None, number of points used)."""
    for r in (radius, 2 * radius):
        near = np.linalg.norm(points_px - pixel, axis=1) <= r
        if near.sum() >= min_points:
            return float(np.median(depths[near])), int(near.sum())
    return None, int(near.sum())


def positions(picks: dict, sparse_dir: Path, cfg: dict, min_points: int = 5) -> tuple[list[dict], list[str]]:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse_dir))
    by_name = {im.name: im for im in rec.images.values()}
    s, F, off = frame_transform(cfg)
    placed, failed = [], []
    for item in picks["pois"]:
        im = by_name.get(item["frame"])
        if im is None:
            failed.append(f"{item['id']}: frame {item['frame']} has no camera pose")
            continue
        cam = rec.cameras[im.camera_id]
        pose = im.cam_from_world()
        obs = [(p.xy, rec.points3D[p.point3D_id].xyz) for p in im.points2D if p.has_point3D() and p.point3D_id in rec.points3D]
        if not obs:
            failed.append(f"{item['id']}: no points in {item['frame']}")
            continue
        px = np.array([o[0] for o in obs])
        in_cam = np.array([pose * o[1] for o in obs])
        pixel = np.asarray(item["pixel"], float)
        depth, used = lift(pixel, px, in_cam[:, 2], float(item.get("radius", 40)), min_points)
        if depth is None:
            failed.append(f"{item['id']}: only {used} points near the pixel in {item['frame']}")
            continue
        ray = cam.cam_from_img(pixel)                       # normalised image plane (x/z, y/z)
        point_cam = np.array([ray[0], ray[1], 1.0]) * depth
        world = pose.inverse() * point_cam
        view = s * F @ world + off
        poi = {k: item[k] for k in ("id", "name", "category", "aliases", "description") if k in item}
        poi["position"] = [round(float(v), 3) for v in view]
        eye = s * F @ im.projection_center() + off                   # where the phone stood: routes approach from this side
        poi["seenFrom"] = [round(float(eye[0]), 3), round(float(eye[2]), 3)]
        for key in ("position", "seenFrom", "standAt"):               # a value set by hand in the picks file wins
            if key in item:
                poi[key] = item[key]
        placed.append(poi)
    return placed, failed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("picks", type=Path)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("config", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--zones", type=Path, default=None, help="JSON list of zones to include")
    ap.add_argument("--min-points", type=int, default=5)
    args = ap.parse_args()
    picks = json.loads(args.picks.read_text(encoding="utf-8"))
    placed, failed = positions(picks, args.sparse, json.loads(args.config.read_text()), args.min_points)
    zones = json.loads(args.zones.read_text(encoding="utf-8")) if args.zones else []
    args.out.write_text(json.dumps({"version": 1, "venue": picks["venue"], "zones": zones, "pois": placed}, indent=1), encoding="utf-8")
    for p in placed:
        print(f"{p['id']:24s} {p['position']}")
    for f in failed:
        print("NOT PLACED:", f)
    print(f"{len(placed)} places written to {args.out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
