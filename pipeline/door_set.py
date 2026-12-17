"""A small training set for the doorways only: one leaf angle per door, so the opening trains sharp instead of to fog.

Usage: python pipeline/door_set.py <doors.json> <big dataset> <frame_times.json> <start.ply> <out dataset> --held <folder of unseen-view renders>

A door leaf that was held at several angles while it was filmed cannot be one solid thing in a static model. doors.json
names, per door, the corners of the moving leaf (shut, seen from the hall, hinge on corners 0 and 3), the moment when it stood
still and at which angle. In every other frame the space it swings through is ignored; so is a strip of tape that was
on the fixed leaf only in some clips. Frames are only left out or masked, never changed. The start model loses the
splats in the swing space except those near the kept angle. Frames that the base model never trained on stay unseen here as well
(every n-th name, so that Brush holds out exactly those).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import pycolmap
from plyfile import PlyData, PlyElement

sys.path.insert(0, str(Path(__file__).parent))
from door_masks import clip_near  # noqa: E402


class Door:
    """Door coordinates: x 0..1 across the moving leaf from its hinge (1..2 is the fixed leaf), y 0..1 down, z metres-free
    depth in leaf widths, positive on the landing side."""

    def __init__(self, spec: dict, hall_eye: np.ndarray):
        self.spec, q = spec, np.array(spec["corners"])
        self.origin, self.right = q[0], ((q[1] - q[0]) + (q[2] - q[3])) / 2
        self.down = ((q[3] - q[0]) + (q[2] - q[1])) / 2
        n = np.cross(self.right, self.down)
        n *= np.linalg.norm(self.right) / np.linalg.norm(n)
        self.out = n if (hall_eye - q.mean(0)) @ n < 0 else -n
        self.inverse = np.linalg.inv(np.c_[self.right, self.down, self.out])

    def local(self, p):
        return (np.asarray(p) - self.origin) @ self.inverse.T

    def world(self, p):
        return self.origin + np.asarray(p) @ np.c_[self.right, self.down, self.out].T

    def swing(self, p) -> tuple[np.ndarray, np.ndarray]:
        """(angle in degrees, distance from the hinge in leaf widths)"""
        u = self.local(p)
        return np.degrees(np.arctan2(u[:, 2], u[:, 0])), np.hypot(u[:, 0], u[:, 2])

    def box(self, p, grow: float = 0.0) -> np.ndarray:
        u, (x0, x1, y0, y1, z0, z1) = self.local(p), self.spec["box"]
        g = grow
        return (u[:, 0] > x0 - g) & (u[:, 0] < x1 + g) & (u[:, 1] > y0 - g / 3) & (u[:, 1] < y1 + g / 3) & (u[:, 2] > z0 - g) & (u[:, 2] < z1 + g)


def load_doors(path: Path) -> list[Door]:
    doc = json.loads(path.read_text())
    return [Door(d, np.array(d["hall_eye"])) for d in doc["doors"]]


def draw(mask, cam, pose, polygon) -> np.ndarray:
    """The polygon (3D, convex) filled in a blank copy of the mask."""
    blank = np.zeros_like(mask)
    seen = clip_near(np.array([pose * p for p in polygon]), 0.02)
    if len(seen) >= 3:
        px = np.clip([cam.img_from_cam(p) for p in seen], -8 * cam.width, 8 * cam.width).astype(np.float32)
        cv2.fillPoly(blank, [np.round(px).astype(np.int32)], 1)
    return blank


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("doors", "big", "times", "start", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--held", type=Path, required=True)
    ap.add_argument("--per-door", type=int, default=260)
    ap.add_argument("--show", type=Path)
    args = ap.parse_args()
    doors, times = load_doors(args.doors), json.loads(args.times.read_text())
    held = {p.stem for p in args.held.glob("*.png")}
    rec = pycolmap.Reconstruction(str(args.big / "sparse/0"))
    ids = np.array(list(rec.points3D.keys()))
    xyz = np.array([rec.points3D[i].xyz for i in ids])
    in_window = lambda name, windows: any(times[name][0].startswith(c) and a <= times[name][1] <= b for c, a, b in windows)
    chosen: dict = {}
    for door in doors:
        votes: dict = {}
        for i in ids[door.box(xyz, 0.15)]:
            for e in rec.points3D[i].track.elements:
                votes[e.image_id] = votes.get(e.image_id, 0) + 1
        names = {rec.images[i].name: n for i, n in votes.items() if n >= 12}
        must = {n for n in names if in_window(n, door.spec["near"])}
        rest = sorted((n for n in names if n not in must), key=lambda n: -names[n])[: max(0, args.per_door - len(must))]
        for n in [*must, *rest]:
            chosen.setdefault(n, set()).add(door.spec["name"])
        print(f"{door.spec['name']}: {len(names)} frames see it, {len(must)} from walking through, {len(rest)} others")
    train, unseen = [sorted(n for n in chosen if (Path(n).stem in held) == h) for h in (False, True)]
    step = len(train) // len(unseen) + 1
    while len(train) // (step - 1) < len(unseen):
        unseen = unseen[:-1]
    order = []                                                           # position 0, step, 2 step ... are the unseen ones
    feed = iter(train)
    for k in range(len(train) + len(unseen)):
        order.append(unseen[k // step] if k % step == 0 and k // step < len(unseen) else next(feed, None))
    order = [n for n in order if n]
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: give a new folder")
    for d in ("images", "masks", "sparse/0"):
        (args.out / d).mkdir(parents=True)
    by_name = {i.name: i for i in rec.images.values()}
    small = pycolmap.Reconstruction()
    for cam in rec.cameras.values():
        small.add_camera_with_trivial_rig(cam)
    names, shown = {}, []
    for k, n in enumerate(order):
        old, new = by_name[n], f"d{k:04d}.jpg"
        names[new] = n
        small.add_image_with_trivial_frame(pycolmap.Image(name=new, camera_id=old.camera_id, image_id=k + 1), old.cam_from_world())
        shutil.copyfile(args.big / "images" / n, args.out / "images" / new)
        cam, pose = rec.cameras[old.camera_id], old.cam_from_world()
        before = args.big / "masks" / f"{Path(n).stem}.png"
        mask = cv2.imread(str(before), cv2.IMREAD_GRAYSCALE) if before.exists() else None
        mask = np.full((cam.height, cam.width), 255, np.uint8) if mask is None else cv2.resize(mask, (cam.width, cam.height), interpolation=cv2.INTER_NEAREST)
        for door in doors:
            if door.spec["name"] not in chosen[n]:
                continue
            y0, y1 = -0.02, 1.02
            opening = draw(mask, cam, pose, door.world([[-0.04, y0, 0], [1.02, y0, 0], [1.02, y1, 0], [-0.04, y1, 0]]))
            landing = door.local(old.projection_center())[2] > 0
            if not in_window(n, door.spec["keep"]):
                if in_window(n, door.spec["open"]) or landing:
                    gone = np.zeros_like(mask)
                    for a in range(0, 135, 6):                           # thin wedges about the hinge, together the whole swing space
                        tips = [(1.06 * np.cos(np.radians(b)), 1.06 * np.sin(np.radians(b))) for b in (a, a + 6.5)]
                        (xa, za), (xb, zb) = tips
                        for x, z in tips:
                            gone |= draw(mask, cam, pose, door.world([[0, y0, 0], [x, y0, z], [x, y1, z], [0, y1, 0]]))
                        gone |= draw(mask, cam, pose, door.world([[xa, y0, za], [xb, y0, zb], [xb, y1, zb], [xa, y1, za]]))
                    mask[(gone & (opening if not landing else 1)) > 0] = 0
                else:
                    mask[opening > 0] = 0                                # shut: the leaf itself
            for clip, since, until, (x0, x1, t0, t1) in door.spec.get("tape", []):
                if in_window(n, [[clip, since, until]]) and not landing:
                    mask[draw(mask, cam, pose, door.world([[x0, t0, 0], [x1, t0, 0], [x1, t1, 0], [x0, t1, 0]])) > 0] = 0
        cv2.imwrite(str(args.out / "masks" / f"d{k:04d}.png"), mask)
        if args.show and k % 11 == 5:
            picture = cv2.imread(str(args.out / "images" / new))
            picture[mask == 0] = (0.4 * picture[mask == 0] + [0, 0, 150]).astype(np.uint8)
            cv2.putText(picture, f"{times[n][0][:3]} {times[n][1]:.0f}s {n[6:11]}", (20, 90), 0, 3, (0, 255, 255), 6)
            shown.append(cv2.resize(picture, (512, 288)))
    for i in ids[:: max(1, len(ids) // 20000)]:
        small.add_point3D(rec.points3D[i].xyz, pycolmap.Track(), rec.points3D[i].color)
    small.write(str(args.out / "sparse/0"))
    (args.out / "names.json").write_text(json.dumps({"step": step, "unseen": [names[f"d{k:04d}.jpg"] for k in range(0, len(order), step)], "names": names}))
    if args.show:
        while len(shown) % 5:
            shown.append(np.zeros_like(shown[0]))
        cv2.imwrite(str(args.show), np.vstack([np.hstack(shown[k:k + 5]) for k in range(0, len(shown), 5)]), [1, 80])

    v = PlyData.read(str(args.start))["vertex"].data
    p = np.c_[v["x"], v["y"], v["z"]].astype(float)
    gone = np.zeros(len(v), bool)
    for door in doors:
        u, (angle, reach) = door.local(p), door.swing(p)
        hit = (u[:, 1] > 0.01) & (u[:, 1] < 0.985) & (reach > 0.04) & (reach < 1.08) & (angle > -4) & (angle < 135)
        keep = np.abs(reach * np.sin(np.radians(angle - door.spec["angle"]))) < 0.09
        print(f"{door.spec['name']}: {(hit & ~keep).sum()} splats of the swing space removed from the start model, {(hit & keep).sum()} kept near {door.spec['angle']} degrees")
        gone |= hit & ~keep
    eyes = [(i.cam_from_world().matrix(), small.cameras[i.camera_id]) for i in small.images.values()]
    seen = np.zeros(len(v), bool)                                        # what no chosen frame looks at only costs time
    for m, cam in eyes[::3]:
        c = p @ m[:, :3].T + m[:, 3]
        f = cam.mean_focal_length()
        seen |= (c[:, 2] > 0) & (np.abs(c[:, 0]) < 1.15 * c[:, 2] * cam.width / 2 / f) & (np.abs(c[:, 1]) < 1.15 * c[:, 2] * cam.height / 2 / f)
    PlyData([PlyElement.describe(v[~gone & seen], "vertex")], text=False).write(str(args.out / "init.ply"))
    print(f"{len(order)} frames ({len(range(0, len(order), step))} unseen, every {step}th), start model {(~gone & seen).sum()} of {len(v)} splats")


if __name__ == "__main__":
    main()
