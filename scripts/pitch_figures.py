"""Floor plan pictures for the finals pitch, drawn from the real camera solves (nothing is illustrated by hand).

Usage: python scripts/pitch_figures.py <sparse> <frame_times.json> <out.png> [--turn degrees] [--color clips|hall]

Grey dots are solved surface points below head height, coloured dots are where the phone was for every frame used.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import pycolmap

CLIPS = {"R01": (61, 122, 255), "R02": (190, 197, 92), "R03": (190, 197, 92), "R04": (219, 139, 201), "R05": (255, 169, 110)}   # BGR
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("sparse", type=Path)
ap.add_argument("times", type=Path)
ap.add_argument("out", type=Path)
ap.add_argument("--turn", type=float, default=None, help="degrees; default: the hall's long side lies across the picture")
ap.add_argument("--flip", action="store_true")
ap.add_argument("--color", choices=["clips", "hall"], default="clips")
ap.add_argument("--size", type=int, default=2200)
args = ap.parse_args()
times = json.loads(args.times.read_text())
rec = pycolmap.Reconstruction(str(args.sparse))
images = sorted((i for i in rec.images.values() if i.has_pose), key=lambda i: i.name)
ups = np.array([i.cam_from_world().rotation.matrix().T @ [0, -1.0, 0] for i in images])
up = np.median(ups, 0)
for _ in range(5):
    up = ups[ups @ (up / np.linalg.norm(up)) > 0.8].mean(0)
up /= np.linalg.norm(up)
a = np.cross(up, [1, 0, 0.01]); a /= np.linalg.norm(a)
b = np.cross(up, a)
eyes = np.array([i.projection_center() for i in images])
middle = np.median(eyes, 0)
e = np.c_[(eyes - middle) @ a, (eyes - middle) @ b]
high = (eyes - middle) @ up
pts = np.array([p.xyz for p in rec.points3D.values() if p.track.length() >= 3 and p.error < 1.5])
p = np.c_[(pts - middle) @ a, (pts - middle) @ b]
level = (pts - middle) @ up
clip = np.array([times[i.name][0][:3] for i in images])
if args.turn is None:
    hall = p[(np.hypot(*(p - np.median(e[clip == "R01"], 0)).T) < 4)]
    angles = np.radians(np.arange(0, 90, 1))
    sharp = [sum((np.histogram(hall @ [np.cos(t + k), np.sin(t + k)], 300)[0].astype(float) ** 2).sum() for k in (0, np.pi / 2)) for t in angles]
    turn = angles[int(np.argmax(sharp))]
else:
    turn = np.radians(args.turn)
R = np.array([[np.cos(turn), np.sin(turn)], [-np.sin(turn), np.cos(turn)]])
e, p = e @ R.T, p @ R.T
if args.flip:
    e[:, 0] *= -1; p[:, 0] *= -1          # a plan seen from above, not from below
lo, hi = np.percentile(e, 0.5, 0), np.percentile(e, 99.5, 0)
pad = 0.12 * (hi - lo).max()
lo, hi = lo - pad, hi + pad
k = args.size / max(hi - lo)
w, h = np.ceil((hi - lo) * k).astype(int)
heat = np.zeros((h, w), np.float32)
ok = (level < np.percentile(high, 98)) & np.all((p > lo) & (p < hi - 1e-6), 1)
xy = ((p[ok] - lo) * k).astype(int)
np.add.at(heat, (xy[:, 1], xy[:, 0]), 1)
heat = cv2.GaussianBlur(np.minimum(heat, 4), (0, 0), 1.2)
shade = np.clip(heat / np.percentile(heat[heat > 0.02], 92), 0, 1) ** 0.6
canvas = np.array([22, 17, 14], np.float32) + shade[..., None] * (np.array([214, 202, 190], np.float32) - [22, 17, 14])
canvas = canvas.astype(np.uint8)
for q, c in zip(((e - lo) * k), clip):
    colour = CLIPS[c] if args.color == "clips" else ((61, 122, 255) if c == "R01" else (200, 170, 120))
    if 0 <= q[0] < w and 0 <= q[1] < h:
        cv2.circle(canvas, (int(q[0]), int(q[1])), max(3, args.size // 420), colour, -1, cv2.LINE_AA)
args.out.parent.mkdir(parents=True, exist_ok=True)
cv2.imwrite(str(args.out), canvas)
print(args.out, canvas.shape, "turn", round(float(np.degrees(turn)), 1), len(images), "frames", len(pts), "points")
