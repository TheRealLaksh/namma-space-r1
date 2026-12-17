"""Place new frames into a finished solve without moving it.

Usage: python pipeline/register_new.py <sparse_in> <database.db> <new_names.json> <sparse_out> [--least 40]

<new_names.json> maps each new frame name to [clip, second]. The new frames must already be in the database with their own
cameras, features and matches (feature_extractor + vocab_tree_matcher limited to the new frames). Every new frame is
placed on its own from its matches to points of the finished model (absolute pose with RANSAC, then refined with the
camera's intrinsics held fixed), best supported first; a placed frame then helps its neighbours. Old cameras and points
do not move. Writes <sparse_out> with ONLY the new frames (poses + their cameras) and <sparse_out>/../register_report.json
with, per clip, how many frames were placed and their reprojection error (px at the solve size).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pycolmap

PAIR = 2147483647


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("sparse", "db", "names", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--least", type=int, default=40, help="matches that must fit the new position")
    ap.add_argument("--max-error", type=float, default=4.0)
    args = ap.parse_args()
    rec, wanted = pycolmap.Reconstruction(str(args.sparse)), json.loads(args.names.read_text())
    con = sqlite3.connect(args.db)
    names = dict(con.execute("select image_id, name from images"))
    camera_of = dict(con.execute("select image_id, camera_id from images"))
    new = {i for i, n in names.items() if n in wanted}
    low = min(new)
    cameras = {}
    for cid, model, w, h, params in con.execute("select camera_id, model, width, height, params from cameras where camera_id in (%s)"
                                                % ",".join(str(camera_of[i]) for i in new)):
        cameras[cid] = pycolmap.Camera(model=pycolmap.CameraModelId(model), width=w, height=h, params=np.frombuffer(params, np.float64), camera_id=cid)
    keys = {i: np.frombuffer(d, np.float32).reshape(r, c)[:, :2] for i, r, c, d in
            con.execute("select image_id, rows, cols, data from keypoints where image_id >= ?", (low,))}
    links: dict = {i: [] for i in new}
    for pid, rows, data in con.execute("select pair_id, rows, data from two_view_geometries where rows >= 15 and pair_id % ? >= ?", (PAIR, low)):
        a, b = (pid - pid % PAIR) // PAIR, pid % PAIR
        m = np.frombuffer(data, np.uint32).reshape(rows, 2)
        if a in new:
            links[a].append((b, m[:, 0], m[:, 1]))
        if b in new:
            links[b].append((a, m[:, 1], m[:, 0]))
    con.close()
    points = {k: p.xyz for k, p in rec.points3D.items()}
    sees = {img.image_id: {k: p.point3D_id for k, p in enumerate(img.points2D) if p.has_point3D()} for img in rec.images.values()}
    print(f"{rec.num_reg_images()} fixed cameras, {len(points)} fixed points, {len(new)} new frames, "
          f"{sum(len(v) for v in links.values())} new links", flush=True)

    options = pycolmap.AbsolutePoseEstimationOptions()
    options.ransac.max_error = args.max_error
    todo, placed, errors = set(new), {}, {}

    def support(i: int) -> dict:
        votes: dict = {}
        for other, mine, theirs in links[i]:
            known = sees.get(other)
            if known:
                for k, j in zip(mine, theirs):
                    if j in known:
                        votes.setdefault(int(k), []).append(known[j])
        return {k: max(set(v), key=v.count) for k, v in votes.items()}

    while todo:
        ranked = sorted(((len(support(i)), i) for i in todo), reverse=True)[:60]
        progress = False
        for _, i in ranked:
            match = support(i)
            if len(match) < args.least:
                continue
            kp, pid = np.array(list(match)), list(match.values())
            xy, xyz = keys[i][kp].astype(float), np.array([points[p] for p in pid])
            answer = pycolmap.estimate_and_refine_absolute_pose(xy, xyz, cameras[camera_of[i]], options)
            if answer is None or answer["num_inliers"] < max(args.least, 0.35 * len(match)):
                continue
            pose, good = answer["cam_from_world"], np.asarray(answer["inlier_mask"], bool)
            cam_pts = (pose.matrix()[:, :3] @ xyz[good].T).T + pose.translation
            proj = np.array(cameras[camera_of[i]].img_from_cam(cam_pts))
            errors[i] = float(np.mean(np.linalg.norm(proj - xy[good], axis=1)))
            placed[i] = (pose, int(good.sum()), len(match))
            sees[i] = {int(k): p for k, p, g in zip(kp, pid, good) if g}
            todo.discard(i)
            progress = True
        if not progress:
            break

    out = pycolmap.Reconstruction()
    for camera in cameras.values():
        out.add_camera_with_trivial_rig(camera)
    for i, (pose, _, _) in sorted(placed.items()):
        out.add_image_with_trivial_frame(pycolmap.Image(name=names[i], camera_id=camera_of[i], image_id=i), pose)
    args.out.mkdir(parents=True, exist_ok=True)
    out.write(str(args.out))
    report: dict = {}
    for i in new:
        clip = wanted[names[i]][0]
        r = report.setdefault(clip, {"frames": 0, "placed": 0, "errors": [], "inliers": [], "missing": []})
        r["frames"] += 1
        if i in placed:
            r["placed"] += 1
            r["errors"].append(errors[i])
            r["inliers"].append(placed[i][1])
        else:
            r["missing"].append(wanted[names[i]][1])
    for clip, r in report.items():
        r["share"] = round(r["placed"] / r["frames"], 3)
        r["mean_error_px"] = round(float(np.mean(r["errors"])), 3) if r["errors"] else None
        r["median_inliers"] = int(np.median(r["inliers"])) if r["inliers"] else 0
        r["missing"] = sorted(r["missing"])
        del r["errors"], r["inliers"]
    (args.out.parent / "register_report.json").write_text(json.dumps(report, indent=1))
    print(json.dumps({c: {k: v for k, v in r.items() if k != "missing"} for c, r in report.items()}, indent=1))


if __name__ == "__main__":
    main()
