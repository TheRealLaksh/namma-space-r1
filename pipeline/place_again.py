"""Place chosen frames again, one by one, against the part of the model that is trusted.

Usage: python pipeline/place_again.py <sparse_in> <database.db> <frame_times.json> <images_dir> <sparse_out>
                                      --again R05:62-84 ... [--unsolved]

A stretch solved in the wrong spot keeps itself there: its frames agree with each other. Here the stretch is taken out
together with the points only it saw, and each frame is placed on its own from its matches to points of the trusted model
(absolute pose with RANSAC), best supported frames first; a placed frame then helps its neighbours. A frame without
enough support stays out. `--unsolved` also tries every extracted frame that has no position yet. Trusted cameras and
their points do not move.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pycolmap

import join_spaces as js



def finish(rec, poses: dict, names: dict, camera_of: dict, keys: dict, out: Path) -> None:
    """Write the model with the new positions; points keep only what trusted cameras saw."""
    for image in list(rec.images.values()):
        old = poses.get(image.image_id)
        if old is None or np.linalg.norm(old[1] - image.projection_center()) > 1e-6:
            rec.deregister_frame(image.frame_id)
    gone = [i.image_id for i in rec.images.values() if not i.has_pose]
    for k in [k for k, p in rec.points3D.items() if p.track.length() < 2]:
        rec.delete_point3D(k)
    fresh = pycolmap.Reconstruction()
    for camera in rec.cameras.values():
        fresh.add_camera_with_trivial_rig(camera)
    where = {}
    for i, (r, c) in sorted(poses.items()):
        fresh.add_image_with_trivial_frame(pycolmap.Image(name=names[i], keypoints=keys[i].astype(np.float64), camera_id=camera_of[i], image_id=i),
                                           pycolmap.Rigid3d(pycolmap.Rotation3d(r), -r @ c))
        where[i] = True
    for p in rec.points3D.values():
        track = pycolmap.Track()
        for e in p.track.elements:
            if e.image_id in where and e.image_id not in gone:
                track.add_element(e.image_id, e.point2D_idx)
        if track.length() >= 2:
            fresh.add_point3D(p.xyz, track, p.color)
    fresh.update_point_3d_errors()
    out.mkdir(parents=True, exist_ok=True)
    fresh.write(str(out))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("sparse", "db", "times", "images", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--again", nargs="*", default=[])
    ap.add_argument("--unsolved", action="store_true")
    ap.add_argument("--least", type=int, default=40, help="matches that must fit the new position")
    args = ap.parse_args()
    rec, times = pycolmap.Reconstruction(str(args.sparse)), json.loads(args.times.read_text())
    spans = [(s.split(":")[0], *map(float, s.split(":")[1].split("-"))) for s in args.again]
    import sqlite3
    with sqlite3.connect(args.db) as con:
        names = dict(con.execute("select image_id, name from images"))
        camera_of = dict(con.execute("select image_id, camera_id from images"))
    doubtful = lambda n: any(times[n][0].startswith(c) and a <= times[n][1] <= b for c, a, b in spans)
    poses, sees = {}, {}                                              # sees[image][keypoint] = 3D point id
    for image in rec.images.values():
        if not doubtful(image.name):
            poses[image.image_id] = (js.rotation(image), image.projection_center())
    trusted = {k: p.xyz for k, p in rec.points3D.items() if sum(e.image_id in poses for e in p.track.elements) >= 2}
    for i in poses:
        sees[i] = {k: p.point3D_id for k, p in enumerate(rec.images[i].points2D) if p.has_point3D() and p.point3D_id in trusted}
    todo = {i for i, n in names.items() if n in times and i not in poses and (doubtful(n) or args.unsolved)}
    pairs = {p: m for p, m in js.read_pairs([args.db]).items() if p[0] in todo or p[1] in todo}
    keys = js.read_keys(args.db)
    links: dict = {i: [] for i in todo}
    for (a, b), m in pairs.items():
        if a in todo:
            links[a].append((b, m[:, 0], m[:, 1]))
        if b in todo:
            links[b].append((a, m[:, 1], m[:, 0]))
    print(f"{len(poses)} trusted cameras, {len(trusted)} trusted points, {len(todo)} frames to place", flush=True)
    options = pycolmap.AbsolutePoseEstimationOptions()
    options.ransac.max_error = 6.0
    placed, failed = [], {}

    def support(i: int) -> dict:
        votes: dict = {}
        for other, mine, theirs in links[i]:
            if other in sees:
                known = sees[other]
                for k, j in zip(mine, theirs):
                    if j in known:
                        votes.setdefault(int(k), []).append(known[j])
        return {k: max(set(v), key=v.count) for k, v in votes.items()}

    while todo:
        ranked = sorted(((len(support(i)), i) for i in todo), reverse=True)[:40]
        progress = False
        for _, i in ranked:
            match = support(i)
            if len(match) < args.least:
                continue
            kp, pid = np.array(list(match)), list(match.values())
            camera = rec.cameras[camera_of[i]]
            answer = pycolmap.estimate_and_refine_absolute_pose(keys[i][kp].astype(float), np.array([trusted[p] for p in pid]), camera, options)
            if answer is None or answer["num_inliers"] < max(args.least, 0.35 * len(match)):
                failed[i] = (len(match), 0 if answer is None else answer["num_inliers"])
                continue
            pose = answer["cam_from_world"]
            r = pose.rotation.matrix()
            poses[i] = (r, -r.T @ pose.translation)
            sees[i] = {int(k): p for k, p, good in zip(kp, pid, answer["inlier_mask"]) if good}
            placed.append((names[i], answer["num_inliers"]))
            todo.discard(i)
            failed.pop(i, None)
            progress = True
        if not progress:
            break
    by_clip: dict = {}
    for n, _ in placed:
        by_clip.setdefault(times[n][0][:3], []).append(times[n][1])
    print(f"placed {len(placed)}, left out {len(todo)}; " + "; ".join(f"{c}: {len(t)} between {min(t):.0f} and {max(t):.0f} s" for c, t in sorted(by_clip.items())))
    finish(rec, poses, names, camera_of, keys, args.out)
    done = pycolmap.Reconstruction(str(args.out))
    print(f"{done.num_reg_images()} cameras, {len(done.points3D)} points, error {done.compute_mean_reprojection_error():.2f} px")


if __name__ == "__main__":
    main()
