"""Viewer settings measured from the capture: eye height, starting view, lens angle and background tone.

Usage: python pipeline/view_settings.py <config.json> <sparse_dir> <cleaned.ply> [--start-frame frame_00360.jpg] [--fov 62]

* eye height: how high the phone really was (median, kept within a person's range), so the visitor sees the rooms from
  where they were filmed, where the model is sharpest;
* start: the position and heading of one filming frame, so the first view is one the camera saw;
* lens angle: narrower than the browser default, closer to the phone, so less unfilmed space is on screen;
* background: the typical colour of the bright model surfaces high up (ceiling and upper walls), so directions the camera
  never saw read as plain surface instead of black holes. No geometry is added.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_levels  # noqa: E402
from build_navgrid import frame_transform  # noqa: E402

SH0 = 0.28209479177387814


def camera_view(rotation_w2c: np.ndarray, centre: np.ndarray, cfg: dict) -> tuple[np.ndarray, float]:
    """(position, yaw in degrees) of a filming camera in the viewer's frame."""
    s, F, off = frame_transform(cfg)
    forward = F @ (rotation_w2c.T @ np.array([0.0, 0.0, 1.0]))
    return s * F @ centre + off, float(np.degrees(np.arctan2(-forward[0], -forward[2])))


def background_tone(heights: np.ndarray, colours: np.ndarray, low: float = 1.8) -> str:
    """Median colour of the bright surfaces above `low` metres, as #rrggbb, softened a little towards grey."""
    luminance = colours @ np.array([0.299, 0.587, 0.114])
    pick = (heights > low) & (luminance > 0.45)
    if pick.sum() < 500:
        return "#bdb8ab"
    tone = np.median(colours[pick], axis=0)
    tone = 0.75 * tone + 0.25 * np.full(3, tone @ np.array([0.299, 0.587, 0.114])) - 0.04
    return "#" + "".join(f"{int(round(255 * v)):02x}" for v in np.clip(tone, 0, 1))


def main() -> None:
    import pycolmap
    from plyfile import PlyData

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("ply", type=Path)
    ap.add_argument("--start-frame", default=None)
    ap.add_argument("--fov", type=float, default=62.0)
    ap.add_argument("--levels", action="store_true", help="the floor has steps: eye height is measured from the floor under each camera")
    args = ap.parse_args()

    cfg = json.loads(args.config.read_text())
    rec = pycolmap.Reconstruction(str(args.sparse))
    s, F, off = frame_transform(cfg)
    centres = np.array([i.projection_center() for i in sorted(rec.images.values(), key=lambda i: i.name)])
    heights = (s * centres @ F.T + off)[:, 1]
    v = PlyData.read(str(args.ply))["vertex"].data
    xyz = s * np.stack([v["x"], v["y"], v["z"]], 1).astype(float) @ F.T + off
    if args.levels:
        floor, measured = floor_levels.path_floor(s * centres @ F.T + off, xyz[v["opacity"] > -0.85])
        heights = heights - floor
        cfg["floorLevels"] = measured
    cfg["eyeY"] = round(float(np.clip(np.median(heights), 1.35, 1.65)), 3)
    cfg["cameraHeightMedianM"] = round(float(np.median(heights)), 3)
    cfg["fov"] = args.fov
    if args.start_frame:
        image = next(i for i in rec.images.values() if i.name == args.start_frame)
        position, yaw = camera_view(image.cam_from_world().rotation.matrix(), image.projection_center(), cfg)
        cfg["start"] = [round(float(position[0]), 3), round(float(position[2]), 3)]
        cfg["startYaw"] = round(yaw, 1)
        cfg["startFrame"] = args.start_frame
    y = xyz[:, 1]
    colour = np.clip(0.5 + SH0 * np.stack([v["f_dc_0"], v["f_dc_1"], v["f_dc_2"]], 1).astype(float), 0, 1)
    cfg["background"] = background_tone(y, colour)
    args.config.write_text(json.dumps(cfg, indent=2))
    print(json.dumps({k: cfg.get(k) for k in ("eyeY", "cameraHeightMedianM", "fov", "start", "startYaw", "background")}))


if __name__ == "__main__":
    main()
