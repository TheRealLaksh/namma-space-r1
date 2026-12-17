"""Draw where an open door leaf would stand at different angles on the frames, to read off its real angle over time.

Usage: python pipeline/leaf_angle.py <leaves.json> <solved_sparse> <frame_times.json> <images> <leaf index> <clip> <from s> <to s> <out.jpg> [--every 1] [--angles 60,75,90,105,120] [--wide 640]

The leaf turns about its hinge edge (corners 0 and 3 in leaves.json) away from the hall. 0 = shut.
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pycolmap

sys.path.insert(0, str(Path(__file__).parent))
from leaf_masks import leaf_corners  # noqa: E402


def turned(quad: np.ndarray, degrees: float, hall_eye: np.ndarray) -> np.ndarray:
    """The leaf's corners after it has turned `degrees` about its hinge, away from the hall side where `hall_eye` stood."""
    hinge = quad[3] - quad[0]
    axis = hinge / np.linalg.norm(hinge)
    normal = np.cross(quad[1] - quad[0], hinge)
    away = -np.sign((hall_eye - quad.mean(0)) @ normal) * normal
    sign = np.sign(np.cross(axis, quad[1] - quad[0]) @ away)
    a = np.radians(degrees) * sign
    out = []
    for p in quad:
        v = p - quad[0]
        out.append(quad[0] + v * np.cos(a) + np.cross(axis, v) * np.sin(a) + axis * (axis @ v) * (1 - np.cos(a)))
    return np.array(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("leaves", "sparse", "times", "images"):
        ap.add_argument(name, type=Path)
    ap.add_argument("leaf", type=int)
    ap.add_argument("clip")
    ap.add_argument("start", type=float)
    ap.add_argument("end", type=float)
    ap.add_argument("out", type=Path)
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--angles", default="60,75,90,105,120")
    ap.add_argument("--quads", type=Path, help="better corners: {leaf name: 4 points}")
    ap.add_argument("--wide", type=int, default=640)
    args = ap.parse_args()
    rec, times = pycolmap.Reconstruction(str(args.sparse)), json.loads(args.times.read_text())
    leaf = json.loads(args.leaves.read_text())["leaves"][args.leaf]
    quad = np.array(json.loads(args.quads.read_text())[leaf["name"]]) if args.quads else leaf_corners(rec, leaf)
    by_name = {i.name: i for i in rec.images.values()}
    eye = by_name[leaf["views"][0]["frame"]].projection_center()
    names = sorted((n for n in by_name if times[n][0].startswith(args.clip) and args.start <= times[n][1] <= args.end), key=lambda n: times[n][1])[:: args.every]
    tiles = []
    for n in names:
        picture, im = cv2.imread(str(args.images / n)), by_name[n]
        cam = rec.cameras[im.camera_id]
        for k, angle in enumerate(map(float, args.angles.split(","))):
            q = turned(quad, angle, eye)
            edge = [im.cam_from_world() * (q[1] * (1 - t) + q[2] * t) for t in np.linspace(0, 1, 20)]
            px = [cam.img_from_cam(p) for p in edge if p[2] > 0.05]
            if len(px) > 1:
                px = np.clip(np.round(px), -9999, 9999).astype(int)
                colour = [(0, 0, 255), (0, 255, 255), (0, 255, 0), (255, 255, 0), (255, 0, 255), (255, 128, 0), (255, 255, 255)][k % 7]
                cv2.polylines(picture, [px], False, colour, 4)
                cv2.putText(picture, f"{angle:.0f}", tuple(int(v) for v in np.clip(px[len(px) // 2], 0, [1540, 880])), 0, 1.4, colour, 4)
        cv2.putText(picture, f"{n[6:11]} {times[n][1]:.1f}s", (10, 60), 0, 2, (0, 255, 255), 5)
        tiles.append(cv2.resize(picture, (args.wide, args.wide * 9 // 16)))
    across = max(1, 2560 // args.wide)
    while len(tiles) % across:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(args.out), np.vstack([np.hstack(tiles[k:k + across]) for k in range(0, len(tiles), across)]), [1, 80])
    print(len(names), "frames")


if __name__ == "__main__":
    main()
