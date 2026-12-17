"""Places from video frames: mark an object on a frame, get its 3D position in the viewer's coordinates.

Usage: python scripts/pois_from_frames.py <picks.json> <sparse_dir> <config.json> <out pois.json> [--zones zones.json]

picks.json: {"venue": "...", "pois": [{"id", "name", "category", "aliases": [], "description",
                                      "frame": "frame_00012.jpg", "pixel": [u, v], "radius": 40}]}
"stand": "frame" ends the route where that very frame was filmed, for large things that only fit in view from further away.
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


def filmed_view(spot: np.ndarray, eyes: np.ndarray, seen: list, frames: list, near: float = 1.3, far: float = 3.4, ideal: float = 2.2) -> np.ndarray | None:
    """Where the phone stood when it filmed this place best: the model is sharpest from there, so routes end there.

    eyes are the filming positions; seen[k] the solved points frame k observed, all in the viewer frame; frames[k] maps a
    viewer point to picture coordinates -1..1 (None when behind). A frame counts when the place is well inside its
    picture and it observed points on it, so a filming spot on the other side of a wall never wins."""
    away = np.hypot(*(eyes - spot)[:, [0, 2]].T)
    best, cost = None, np.inf
    for k in np.flatnonzero((away >= near) & (away <= far)):
        at = frames[k](spot)
        if at is None or np.abs(at).max() > 0.75 or (np.linalg.norm(seen[k] - spot, axis=1) < 0.4).sum() < 3:
            continue
        c = abs(away[k] - ideal) + 0.8 * np.hypot(*at)
        if c < cost:
            best, cost = eyes[k], c
    return best


def positions(picks: dict, sparse_dir: Path, cfg: dict, min_points: int = 5) -> tuple[list[dict], list[str]]:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse_dir))
    by_name = {im.name: im for im in rec.images.values()}
    s, F, off = frame_transform(cfg)
    placed, failed = [], []
    images = [im for im in rec.images.values()]
    eyes = np.array([s * F @ im.projection_center() + off for im in images])
    seen = [s * np.array([rec.points3D[p.point3D_id].xyz for p in im.points2D if p.has_point3D()]).reshape(-1, 3) @ F.T + off for im in images]

    def framer(im):
        camera, pose = rec.cameras[im.camera_id], im.cam_from_world()

        def at(point):
            local = pose * (F.T @ ((np.asarray(point) - off) / s))
            uv = camera.img_from_cam(local) if local[2] > 0.1 else None
            return None if uv is None else 2 * np.asarray(uv) / [camera.width, camera.height] - 1
        return at

    frames = [framer(im) for im in images]
    cloud = np.array([p.xyz for p in rec.points3D.values()])
    for item in picks["pois"]:
        im = by_name.get(item["frame"])
        if im is None:
            failed.append(f"{item['id']}: frame {item['frame']} has no camera pose")
            continue
        cam = rec.cameras[im.camera_id]
        pose = im.cam_from_world()
        obs = [(p.xy, rec.points3D[p.point3D_id].xyz) for p in im.points2D if p.has_point3D() and p.point3D_id in rec.points3D]
        pixel, radius = np.asarray(item["pixel"], float), float(item.get("radius", 40))
        depth, used = None, 0
        if obs:
            px = np.array([o[0] for o in obs])
            in_cam = np.array([pose * o[1] for o in obs])
            depth, used = lift(pixel, px, in_cam[:, 2], radius, min_points)
        if depth is None:                                   # a frame placed later has few points of its own: use everyone's
            local = cloud @ pose.rotation.matrix().T + pose.translation
            front = local[:, 2] > 0.1
            local = local[front]
            uv = np.asarray(cam.img_from_cam(local))
            near = np.linalg.norm(uv - pixel, axis=1) <= 1.5 * radius
            if near.sum() >= min_points:
                depth, used = float(np.percentile(local[near, 2], 25)), int(near.sum())   # the front surface, not the wall behind
                print(f"{item['id']}: depth {s * depth:.2f} m from {used} points of other frames (spread {s * np.ptp(local[near, 2]):.2f} m)")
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
        stood = eye if item.get("stand") == "frame" else filmed_view(np.array(poi["position"]), eyes, seen, frames)
        if stood is not None:
            poi["standAt"] = [round(float(stood[0]), 3), round(float(stood[2]), 3)]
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
