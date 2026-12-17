"""Masks for training: hide a door leaf in the shots where it stood shut, and people everywhere.

Usage: python pipeline/leaf_masks.py <leaves.json> <solved_sparse> <frame_times.json> <undistorted_dataset> [--people <dir>] [--show <dir>]

leaves.json: {"leaves": [{"name", "views": [{"frame": "frame_00000.jpg", "corners": [[u, v] x 4]}, ...],
                          "open": [["R02", from, to], ...]}]}
"things" hides an object that was carried away later, so the model shows the place without it:
            "things": [{"name", "views": [{"frame", "pixel"}, ...], "radius": 0.2, "hide": [["R05", from, to], ...]}]
(radius in model units; a round patch around the object's centre is ignored during its `hide` moments).
The four corners of the leaf, marked on two or more original frames, are triangulated, so no wall or floor has to be
known (door_masks.py needs the viewer frame; this works for doors at any angle and height). Outside its `open` moments
the leaf is blacked out wherever it is really seen: the frame must look at it and share solved points with it, so a leaf
behind another wall is left alone. Masks land in <undistorted_dataset>/masks (255 train, 0 ignore), next to `images`.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pycolmap

from door_masks import clip_near


def triangulate(rec, views: list[tuple[str, list[float]]]) -> tuple[np.ndarray, float, float]:
    """(point, worst reprojection error in pixels, widest angle in degrees) of one spot marked on original frames."""
    by_name = {i.name: i for i in rec.images.values()}
    rows, rays, used = [], [], []
    for name, pixel in views:
        image = by_name.get(name)
        if image is None:
            continue
        xy = rec.cameras[image.camera_id].cam_from_img(np.asarray(pixel, float))
        m = image.cam_from_world().matrix()
        rows += [xy[0] * m[2] - m[0], xy[1] * m[2] - m[1]]
        ray = m[:, :3].T @ np.array([*xy, 1.0])
        rays.append(ray / np.linalg.norm(ray))
        used.append((image, pixel))
    if len(used) < 2:
        raise LookupError(f"only {len(used)} of {len(views)} marked frames are in the model")
    point = np.linalg.svd(np.array(rows))[2][-1]
    point = point[:3] / point[3]
    errors = []
    for image, pixel in used:
        seen = rec.cameras[image.camera_id].img_from_cam(image.cam_from_world() * point)
        errors.append(np.inf if seen is None else np.linalg.norm(seen - pixel))          # None: behind the camera
    angle = max(np.degrees(np.arccos(np.clip(a @ b, -1, 1))) for a in rays for b in rays)
    return point, float(max(errors)), float(angle)


def leaf_corners(rec, leaf: dict) -> np.ndarray:
    corners = []
    for k in range(4):
        point, error, angle = triangulate(rec, [(v["frame"], v["corners"][k]) for v in leaf["views"]])
        print(f"{leaf['name']} corner {k}: error {error:.1f} px, angle {angle:.1f} deg")
        corners.append(point)
    return np.array(corners)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("leaves", "sparse", "times", "dataset"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--people", type=Path)
    ap.add_argument("--show", type=Path, help="write a few frames with the masks drawn in")
    ap.add_argument("--least-points", type=int, default=3)
    args = ap.parse_args()
    solved, times = pycolmap.Reconstruction(str(args.sparse)), json.loads(args.times.read_text())
    flat = pycolmap.Reconstruction(str(args.dataset / "sparse/0"))
    leaves = []
    for leaf in json.loads(args.leaves.read_text())["leaves"]:
        quad = leaf_corners(solved, leaf)
        reach = 0.25 * np.linalg.norm(quad[0] - quad[3])
        edges = np.array([p.xyz for p in solved.points3D.values()])
        ids = np.array(list(solved.points3D.keys()))
        normal = np.cross(quad[1] - quad[0], quad[3] - quad[0])
        normal /= np.linalg.norm(normal)
        near = (np.abs((edges - quad[0]) @ normal) < 0.15 * reach) & (np.linalg.norm(edges - quad.mean(0), axis=1) < 3 * reach)
        seen: dict = {}
        for k in ids[near]:
            for e in solved.points3D[k].track.elements:
                seen[e.image_id] = seen.get(e.image_id, 0) + 1
        watchers = {solved.images[i].name for i, n in seen.items() if n >= args.least_points}
        leaves.append((leaf, quad, watchers))
        print(f"{leaf['name']}: {near.sum()} solved points on it, seen by {len(watchers)} frames")
    things = []
    for thing in json.loads(args.leaves.read_text()).get("things", []):
        centre, error, angle = triangulate(solved, [(v["frame"], v["pixel"]) for v in thing["views"]])
        print(f"{thing['name']}: error {error:.1f} px, angle {angle:.1f} deg")
        things.append((thing, centre))
    out = args.dataset / "masks"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if args.show:
        shutil.rmtree(args.show, ignore_errors=True)
        args.show.mkdir(parents=True)
    people = hidden = carried = 0
    for image in flat.images.values():
        cam = flat.cameras[image.camera_id]
        mask = np.full((cam.height, cam.width), 255, np.uint8)
        person = args.people / f"{Path(image.name).stem}.png" if args.people else None
        if person and person.exists():
            mask = cv2.resize(cv2.imread(str(person), cv2.IMREAD_GRAYSCALE), (cam.width, cam.height), interpolation=cv2.INTER_NEAREST)
            people += 1
        clip, t = times[image.name]
        for leaf, quad, watchers in leaves:
            if image.name not in watchers or any(clip.startswith(c) and a <= t <= b for c, a, b in leaf["open"]):
                continue
            polygon = clip_near(np.array([image.cam_from_world() * p for p in quad]), 0.02)
            if len(polygon) < 3:
                continue
            pixels = np.clip([cam.img_from_cam(p) for p in polygon], -4 * cam.width, 4 * cam.width)
            cv2.fillPoly(mask, [np.round(pixels).astype(np.int32)], 0)
            hidden += 1
        for thing, centre in things:
            local = image.cam_from_world() * centre
            if local[2] < thing["radius"] or not any(clip.startswith(c) and a <= t <= b for c, a, b in thing["hide"]):
                continue
            u, v = cam.img_from_cam(local)
            size = cam.mean_focal_length() * thing["radius"] / local[2]
            if -size < u < cam.width + size and -size < v < cam.height + size:
                cv2.circle(mask, (round(u), round(v)), round(size), 0, -1)
                carried += 1
        if (mask == 0).any():
            cv2.imwrite(str(out / f"{Path(image.name).stem}.png"), mask)
            if args.show:
                picture = cv2.imread(str(args.dataset / "images" / image.name))
                picture[mask == 0] = (0.4 * picture[mask == 0] + 0.6 * np.array([0, 0, 255])).astype(np.uint8)
                cv2.putText(picture, f"{clip[:3]} {int(t) // 60}:{int(t) % 60:02d}", (20, 60), 0, 2, (0, 255, 255), 4)
                cv2.imwrite(str(args.show / image.name), cv2.resize(picture, (480, 270)))
    print(f"people masked in {people} frames, shut leaves in {hidden}, carried things in {carried}")


if __name__ == "__main__":
    main()
