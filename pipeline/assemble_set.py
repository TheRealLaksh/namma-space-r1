"""Training set for the next build: the old set with blurred frames switched off, plus newly placed frames.

Usage: python pipeline/assemble_set.py <old_ds> <old_scores.json> <frame_times.json> <out_ds> [--init scene.ply]
                                       [--new <undistorted_new_dir> --new-masks <dir>] [--near 1.0] [--cap 0.15]

Brush holds out every 20th picture by sorted name, so no old picture is removed or renamed: a motion-blurred one (listed
as soft by blur_scores.py) gets an all-black mask instead (0 = ignore), which keeps the held-out split identical. A soft
picture stays as it is when it is a held-out one (sorted index 0 or 19 modulo 20, to be safe either way), or when no sharp
picture of the same clip lies within `--near` seconds (it is the only one covering that moment). New pictures are named to
sort after every old one. Pictures, masks and the start model are hard links where possible.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

import cv2
import numpy as np
import pycolmap


def link(src: Path, dst: Path) -> None:
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def switched_off(names: list[str], scores: dict, near: float, cap: float) -> tuple[list[str], dict]:
    """Which old pictures get an ignore mask, and why the other soft ones stay."""
    order = {n: k for k, n in enumerate(sorted(names))}
    sharp_times: dict[str, list[float]] = {}
    for n in names:
        if not scores[n]["soft"]:
            sharp_times.setdefault(scores[n]["clip"], []).append(scores[n]["t"])
    off, kept = [], {}
    for n in sorted(names, key=lambda n: scores[n]["relative"]):
        s = scores[n]
        if not s["soft"]:
            continue
        if order[n] % 20 in (0, 19):
            kept[n] = "held-out position"
        elif not sharp_times.get(s["clip"]) or min(abs(t - s["t"]) for t in sharp_times[s["clip"]]) > near:
            kept[n] = "only picture of that moment"
        elif len(off) >= cap * len(names):
            kept[n] = "cap reached"
        else:
            off.append(n)
    return sorted(off), kept


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("old", "scores", "times", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--init", type=Path)
    ap.add_argument("--new", type=Path, help="image_undistorter output for the new frames (images/, sparse/)")
    ap.add_argument("--new-masks", type=Path)
    ap.add_argument("--near", type=float, default=1.0)
    ap.add_argument("--cap", type=float, default=0.15)
    args = ap.parse_args()
    scores = json.loads(args.scores.read_text())
    rec = pycolmap.Reconstruction(str(args.old / "sparse/0"))
    names = [i.name for i in rec.images.values()]
    off, kept = switched_off(names, scores, args.near, args.cap)
    for sub in ("images", "masks", "sparse/0"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)
    for n in names:
        link(args.old / "images" / n, args.out / "images" / n)
    size = {}
    for n in names:
        mask = args.old / "masks" / (Path(n).stem + ".png")
        target = args.out / "masks" / mask.name
        if n in off:
            cam = rec.cameras[next(i.camera_id for i in rec.images.values() if i.name == n)]
            size[n] = (cam.height, cam.width)
            cv2.imwrite(str(target), np.zeros(size[n], np.uint8))
        elif mask.exists():
            link(mask, target)
    added = []
    if args.new:
        new = pycolmap.Reconstruction(str(args.new / "sparse"))
        taken = set(rec.images)
        renumber = {}
        used = {i.camera_id for i in new.images.values()}
        for cam in (c for c in new.cameras.values() if c.camera_id in used):
            cid = max(rec.cameras) + 1
            renumber[cam.camera_id] = cid
            fresh = pycolmap.Camera(model=cam.model, width=cam.width, height=cam.height, params=cam.params, camera_id=cid)
            rec.add_camera_with_trivial_rig(fresh)
        for img in sorted(new.images.values(), key=lambda i: i.name):
            assert img.name > max(names), img.name
            iid = img.image_id if img.image_id not in taken else max(taken) + 1
            taken.add(iid)
            rec.add_image_with_trivial_frame(pycolmap.Image(name=img.name, camera_id=renumber[img.camera_id], image_id=iid), img.cam_from_world())
            link(args.new / "images" / img.name, args.out / "images" / img.name)
            if args.new_masks and (args.new_masks / (Path(img.name).stem + ".png")).exists():
                link(args.new_masks / (Path(img.name).stem + ".png"), args.out / "masks" / (Path(img.name).stem + ".png"))
            added.append(img.name)
    rec.write(str(args.out / "sparse/0"))
    if args.init:
        link(args.init, args.out / "init.ply")
    report = {"old": len(names), "switched_off": off, "soft_but_kept": kept, "new": len(added),
              "total": len(names) + len(added), "masks": len(list((args.out / "masks").glob("*.png")))}
    (args.out.parent / "assemble_report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps({k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in report.items()}))


if __name__ == "__main__":
    main()
