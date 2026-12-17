"""Training masks that hide a door in the shots where it stood shut, so the model keeps it open.

Usage: python pipeline/door_masks.py <doors.json> <sparse_dir> <config.json> <masks_dir>

A walkthrough films a doorway twice: shut at first, open when walked through. A static 3D model cannot hold both, and
the result is a half-transparent panel across the opening. Each door in doors.json is its rectangle on the wall, marked on
one frame; every earlier frame filmed from the same side gets a mask (255 train, 0 ignore) with that rectangle blacked
out. Brush reads a `masks` folder next to `images`. Nothing in the video or frames is changed.

doors.json: {"doors": [{"name", "wall_z": -2.69, "frame": "frame_00344.jpg", "corners": [[u, v], ...],
                        "closed_before": 430}]}   corners: at least the two top corners, on the undistorted frame
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_navgrid import frame_transform  # noqa: E402

NEAR = 0.05          # metres: polygon parts closer to the camera than this are clipped away


def on_wall(origin: np.ndarray, ray: np.ndarray, wall_z: float) -> np.ndarray:
    """Where a viewing ray meets the wall plane z = wall_z (viewer frame)."""
    if abs(ray[2]) < 1e-9 or (wall_z - origin[2]) / ray[2] <= 0:
        raise SystemExit("a door corner does not look at its wall; check wall_z and the marked pixels")
    return origin + ray * ((wall_z - origin[2]) / ray[2])


def door_rectangle(corners: np.ndarray, floor: float = 0.0, margin: float = 0.01) -> np.ndarray:
    """The door as a rectangle on the wall from the lifted corners: x from their extremes, floor to the top corners."""
    xs, ys = corners[:, 0], corners[:, 1]
    x0, x1 = xs.min() + margin, xs.max() - margin
    top = np.median(np.sort(ys)[-2:])
    z = corners[:, 2].mean()
    return np.array([[x0, floor + 0.02, z], [x1, floor + 0.02, z], [x1, top, z], [x0, top, z]])


def clip_near(points: np.ndarray, near: float = NEAR) -> np.ndarray:
    """Clips a polygon in camera coordinates against the plane z = near (Sutherland-Hodgman)."""
    out = []
    for a, b in zip(points, np.roll(points, -1, axis=0)):
        a_in, b_in = a[2] >= near, b[2] >= near
        if a_in:
            out.append(a)
        if a_in != b_in:
            t = (near - a[2]) / (b[2] - a[2])
            out.append(a + t * (b - a))
    return np.array(out)


def frame_number(name: str) -> int:
    return int(re.search(r"(\d+)\.\w+$", name).group(1))


def make_masks(spec: dict, sparse: Path, cfg: dict, out: Path) -> dict:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse))
    s, F, off = frame_transform(cfg)
    by_name = {im.name: im for im in rec.images.values()}
    doors = []
    for door in spec["doors"]:
        im = by_name[door["frame"]]
        cam = rec.cameras[im.camera_id]
        rotation = im.cam_from_world().rotation.matrix()
        eye = s * F @ im.projection_center() + off
        lifted = []
        for pixel in door["corners"]:
            x, y = cam.cam_from_img(np.asarray(pixel, float))
            ray = F @ (rotation.T @ np.array([x, y, 1.0]))
            lifted.append(on_wall(eye, ray, door["wall_z"]))
        rectangle = door_rectangle(np.array(lifted))
        doors.append({**door, "rectangle": rectangle, "side": np.sign(eye[2] - door["wall_z"])})
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    counts = {d["name"]: 0 for d in doors}
    for im in rec.images.values():
        cam = rec.cameras[im.camera_id]
        eye = s * F @ im.projection_center() + off
        rotation = im.cam_from_world().rotation.matrix()
        mask = np.full((cam.height, cam.width), 255, np.uint8)
        for d in doors:
            if frame_number(im.name) >= d["closed_before"] or np.sign(eye[2] - d["wall_z"]) != d["side"]:
                continue
            model = (d["rectangle"] - off) @ F / s                      # viewer frame back to the model frame
            in_cam = model @ rotation.T + im.cam_from_world().translation
            polygon = clip_near(in_cam, NEAR / s)
            if len(polygon) < 3:
                continue
            pixels = np.array([cam.img_from_cam(p) for p in polygon])
            pixels = np.clip(pixels, -4 * max(mask.shape), 4 * max(mask.shape))
            before = int((mask == 0).sum())
            cv2.fillPoly(mask, [np.round(pixels).astype(np.int32)], 0)
            counts[d["name"]] += int((mask == 0).sum()) > before
        if (mask == 0).any():
            cv2.imwrite(str(out / (Path(im.name).stem + ".png")), mask)
    return {"masked_frames": counts, "rectangles": {d["name"]: np.round(d["rectangle"], 3).tolist() for d in doors}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doors", type=Path)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("config", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    result = make_masks(json.loads(args.doors.read_text(encoding="utf-8")), args.sparse, json.loads(args.config.read_text()), args.out)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
