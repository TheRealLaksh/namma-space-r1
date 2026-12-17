"""Bring a separate solve of the new clips into the finished model, using the new frames already placed against it.

Usage: python pipeline/align_new.py <newsolve_dir> <anchors_sparse> <new_names.json> <out_sparse> [--limit-m 0.10 --scale 2.226]

The close-up seat frames match each other well but old frames poorly, so only some could be placed directly
(register_new.py). The new clips are solved on their own (COLMAP mapper on the new frames only, intrinsics held at the
old iPhone values), and every sub-model is moved onto the finished model by the similarity (scale, rotation, shift) that
best maps its camera centres onto the directly placed ones (RANSAC, inliers within `--limit-m` metres). A sub-model with
fewer than 8 agreeing anchors is not used. Old cameras do not move. Writes the new frames only, plus align_report.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap

from join_spaces import similarity


def ransac(a: np.ndarray, b: np.ndarray, limit: float, rounds: int = 3000):
    rng, best = np.random.default_rng(0), np.zeros(len(a), bool)
    for _ in range(rounds):
        k = rng.choice(len(a), 3, replace=False)
        s, r, t = similarity(a[k], b[k])
        ok = np.linalg.norm(b - (s * a @ r.T + t), axis=1) < limit
        if ok.sum() > best.sum():
            best = ok
    if best.sum() < 3:
        return None
    return (*similarity(a[best], b[best]), best)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n in ("solve", "anchors", "names", "out"):
        ap.add_argument(n, type=Path)
    ap.add_argument("--limit-m", type=float, default=0.10)
    ap.add_argument("--scale", type=float, default=2.226)
    a = ap.parse_args()
    anchors = pycolmap.Reconstruction(str(a.anchors))
    names = json.loads(a.names.read_text())
    at = {i.name: i for i in anchors.images.values()}
    out = pycolmap.Reconstruction()
    report, done = {"models": []}, set()
    for sub in sorted(p for p in a.solve.iterdir() if (p / "images.bin").exists()):
        rec = pycolmap.Reconstruction(str(sub))
        common = [i for i in rec.images.values() if i.name in at]
        entry = {"model": sub.name, "frames": rec.num_reg_images(), "anchors": len(common)}
        report["models"].append(entry)
        if len(common) < 8:
            entry["used"] = False
            continue
        src = np.array([i.projection_center() for i in common])
        dst = np.array([at[i.name].projection_center() for i in common])
        fit = ransac(src, dst, a.limit_m / a.scale)
        if fit is None or fit[3].sum() < 8:
            entry["used"] = False
            continue
        s, r, t, ok = fit
        res = np.linalg.norm(dst - (s * src @ r.T + t), axis=1) * a.scale
        rot = []
        for i, good in zip(common, ok):                               # viewing direction agreement on the inliers
            if good:
                ra = i.cam_from_world().rotation.matrix() @ r.T
                rb = at[i.name].cam_from_world().rotation.matrix()
                rot.append(np.degrees(np.arccos(np.clip((np.trace(ra.T @ rb) - 1) / 2, -1, 1))))
        entry.update(used=True, inliers=int(ok.sum()), median_residual_m=round(float(np.median(res[ok])), 3),
                     max_inlier_residual_m=round(float(res[ok].max()), 3), median_angle_deg=round(float(np.median(rot)), 2))
        rec.transform(pycolmap.Sim3d(s, pycolmap.Rotation3d(r), t))
        for cam in rec.cameras.values():
            if not out.exists_camera(cam.camera_id):
                out.add_camera_with_trivial_rig(cam)
        for i in rec.images.values():
            if i.name in done:
                continue
            done.add(i.name)
            out.add_image_with_trivial_frame(pycolmap.Image(name=i.name, camera_id=i.camera_id, image_id=i.image_id), i.cam_from_world())
    for i in anchors.images.values():                                 # directly placed frames that no sub-model holds
        if i.name not in done:
            if not out.exists_camera(i.camera_id):
                out.add_camera_with_trivial_rig(anchors.cameras[i.camera_id])
            out.add_image_with_trivial_frame(pycolmap.Image(name=i.name, camera_id=i.camera_id, image_id=i.image_id), i.cam_from_world())
            done.add(i.name)
    per_clip: dict = {}
    for n, (clip, _) in names.items():
        c = per_clip.setdefault(clip, {"frames": 0, "placed": 0})
        c["frames"] += 1
        c["placed"] += n in done
    report["clips"] = per_clip
    a.out.mkdir(parents=True, exist_ok=True)
    out.write(str(a.out))
    (a.out.parent / "align_report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
