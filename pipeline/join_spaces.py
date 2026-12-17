"""Join two separately solved spaces (for example a hall and its lobby) into one camera model.

Usage: python pipeline/join_spaces.py <workdir> <hall_sparse> <lobby_sparse> <hall_db> <lobby_db> <out_dir> [--colmap colmap.exe]

Rooms with look-alike doors, walls and seat rows confuse a solve of everything at once: one space is folded onto the
other. Solved apart, each comes out right. They are joined by the frames filmed while walking through the doors, which
both solves contain: a scale, rotation and shift is fitted to those shared cameras. A camera is kept only when its
position agrees with most of its own image matches. The kept cameras are triangulated and bundle adjusted together, the
removed ones get one chance to be placed again, and the same check drops what is still wrong. Nothing is modelled by hand.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pycolmap

PAIR = 2147483647


def similarity(a: np.ndarray, b: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
    """Scale, rotation, shift with b = s * R @ a + t in the least squares sense (Umeyama)."""
    ma, mb = a.mean(0), b.mean(0)
    u, d, vt = np.linalg.svd((b - mb).T @ (a - ma) / len(a))
    sign = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    r = u @ sign @ vt
    s = float(np.trace(np.diag(d) @ sign) / ((a - ma) ** 2).sum(1).mean())
    return s, r, mb - s * r @ ma


def robust_similarity(a: np.ndarray, b: np.ndarray, limit: float, rounds: int = 4000) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
    rng, best = np.random.default_rng(0), np.zeros(len(a), bool)
    for _ in range(rounds):
        k = rng.choice(len(a), 3, replace=False)
        s, r, t = similarity(a[k], b[k])
        if 0.2 < s < 5:
            ok = np.linalg.norm(b - (s * a @ r.T + t), axis=1) < limit
            if ok.sum() > best.sum():
                best = ok
    if best.sum() < 10:
        raise SystemExit(f"only {best.sum()} shared cameras agree: the two solves cannot be joined")
    return (*similarity(a[best], b[best]), best)


def rotation(image) -> np.ndarray:
    return image.cam_from_world().rotation.matrix()


def sampson_px(ka, kb, ra, ca, rb, cb, xa, xb) -> np.ndarray:
    """Distance in pixels of matched points from what the two camera poses predict."""
    r = rb @ ra.T
    t = rb @ (ca - cb)
    n = np.linalg.norm(t)
    if n < 1e-9:
        return np.zeros(len(xa))
    t = t / n
    e = np.array([[0, -t[2], t[1]], [t[2], 0, -t[0]], [-t[1], t[0], 0]]) @ r
    f = np.linalg.inv(kb).T @ e @ np.linalg.inv(ka)
    pa, pb = np.c_[xa, np.ones(len(xa))], np.c_[xb, np.ones(len(xb))]
    la, lb = pa @ f.T, pb @ f
    return np.abs((pb * la).sum(1)) / np.sqrt(la[:, 0] ** 2 + la[:, 1] ** 2 + lb[:, 0] ** 2 + lb[:, 1] ** 2 + 1e-12)


def agreeing(poses: dict, k: dict, pairs: dict, keys: dict, limit: float = 6.0, least: float = 0.5) -> tuple[set, dict]:
    """Cameras whose matches mostly fit their position. Weakest first, so one bad camera does not condemn its neighbours."""
    links: dict = {n: {} for n in poses}
    for (a, b), m in pairs.items():
        if a in poses and b in poses:
            err = sampson_px(k[a], k[b], *poses[a], *poses[b], keys[a][m[:, 0]], keys[b][m[:, 1]])
            fits, weight = float(np.median(err) < limit), min(len(m), 200)
            links[a][b] = links[b][a] = (fits * weight, weight)
    alive = set(poses)

    def share(n: int) -> float:
        rows = [v for o, v in links[n].items() if o in alive]
        return sum(v[0] for v in rows) / sum(v[1] for v in rows) if rows else 0.0

    while True:
        scores = {n: share(n) for n in alive}
        bad = sorted((n for n in alive if scores[n] < least), key=scores.get)
        if not bad:
            return alive, scores
        alive -= set(bad[:max(1, len(bad) // 4)])


def read_pairs(dbs: list[Path], least: int = 20) -> dict:
    pairs = {}
    for db in dbs:
        with sqlite3.connect(db) as con:
            for pid, rows, data in con.execute("select pair_id, rows, data from two_view_geometries where rows >= ?", (least,)):
                pairs[((pid - pid % PAIR) // PAIR, pid % PAIR)] = np.frombuffer(data, np.uint32).reshape(rows, 2)
    return pairs


def read_keys(db: Path) -> dict:
    with sqlite3.connect(db) as con:
        return {i: np.frombuffer(d, np.float32).reshape(r, c)[:, :2] if r else np.zeros((0, 2), np.float32)      # a blank wall has none
                for i, r, c, d in con.execute("select image_id, rows, cols, data from keypoints")}


def merge_database(target: Path, source: Path) -> None:
    """Adds the matches of `source` that `target` lacks."""
    con = sqlite3.connect(target)
    con.execute("attach ? as other", (str(source),))
    for table in ("matches", "two_view_geometries"):
        con.execute(f"insert or ignore into {table} select * from other.{table}")
    con.commit()
    con.close()


def build(poses: dict, names: dict, camera_of: dict, cameras: dict, keys: dict) -> pycolmap.Reconstruction:
    rec = pycolmap.Reconstruction()
    for camera in cameras.values():
        rec.add_camera_with_trivial_rig(camera)
    for i, (r, c) in sorted(poses.items()):
        image = pycolmap.Image(name=names[i], keypoints=keys[i].astype(np.float64), camera_id=camera_of[i], image_id=i)
        rec.add_image_with_trivial_frame(image, pycolmap.Rigid3d(pycolmap.Rotation3d(r), -r @ c))
    return rec


def poses_of(rec) -> dict:
    return {i.image_id: (rotation(i), i.projection_center()) for i in rec.images.values() if i.has_pose}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("work", "hall", "lobby", "hall_db", "lobby_db", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--colmap", type=Path, default=Path(__file__).resolve().parent.parent / "tools/colmap/app/bin/colmap.exe")
    args = ap.parse_args()
    hall, lobby = pycolmap.Reconstruction(str(args.hall)), pycolmap.Reconstruction(str(args.lobby))
    ph, pl = poses_of(hall), poses_of(lobby)
    shared = sorted(set(ph) & set(pl))
    step = np.median(np.linalg.norm(np.diff(np.array([pl[i][1] for i in sorted(pl)]), axis=0), axis=1))
    s, r, t, ok = robust_similarity(np.array([ph[i][1] for i in shared]), np.array([pl[i][1] for i in shared]), max(0.25, 3 * step))
    print(f"shared cameras {len(shared)}, agreeing {ok.sum()}, scale {s:.4f}")
    moved = {i: (rot @ r.T, s * r @ c + t) for i, (rot, c) in ph.items()}

    cameras = {**hall.cameras, **lobby.cameras}
    images = {**hall.images, **lobby.images}
    names, camera_of = {i: im.name for i, im in images.items()}, {i: im.camera_id for i, im in images.items()}
    k = {i: cameras[c].calibration_matrix() for i, c in camera_of.items()}
    keys = read_keys(args.hall_db)                                    # the hall file also holds the added frames
    report: dict = {"shared": len(shared), "agreeing": int(ok.sum()), "scale": s}

    kept = {}
    for label, poses, db in (("hall", moved, args.hall_db), ("lobby", pl, args.lobby_db)):
        alive, _ = agreeing(poses, k, read_pairs([db]), keys)
        report[label] = {"solved": len(poses), "kept": len(alive)}
        print(label, report[label], flush=True)
        for i in alive:                                              # at the doors: take the lobby's version, the join is fitted to it
            kept[i] = poses[i]
    out: Path = args.out
    shutil.rmtree(out, ignore_errors=True)
    for folder in ("start", "points", "adjusted", "placed", "final"):
        (out / folder).mkdir(parents=True)
    db = out / "database.db"
    shutil.copy2(args.hall_db, db)
    merge_database(db, args.lobby_db)
    build(kept, names, camera_of, cameras, keys).write(str(out / "start"))

    def colmap(*cmd) -> None:
        with (out / "log.txt").open("a") as log:
            subprocess.run([str(args.colmap), *map(str, cmd)], check=True, stdout=log, stderr=log)
        print("done:", cmd[0], flush=True)

    tri = ("--database_path", db, "--image_path", args.work / "images")
    ba = ("--BundleAdjustmentCeres.max_num_iterations", 40)
    colmap("point_triangulator", *tri, "--input_path", out / "start", "--output_path", out / "points")
    colmap("bundle_adjuster", "--input_path", out / "points", "--output_path", out / "adjusted", *ba)
    colmap("image_registrator", "--database_path", db, "--input_path", out / "adjusted", "--output_path", out / "placed")
    rec = pycolmap.Reconstruction(str(out / "placed"))
    poses = poses_of(rec)
    pairs = read_pairs([db])
    k = {i.image_id: rec.cameras[i.camera_id].calibration_matrix() for i in rec.images.values()}
    alive, _ = agreeing(poses, k, pairs, keys)
    report["placed"], report["final"] = len(poses), len(alive)
    names.update({i.image_id: i.name for i in rec.images.values()})
    camera_of.update({i.image_id: i.camera_id for i in rec.images.values()})
    shutil.rmtree(out / "start")
    (out / "start").mkdir()
    build({i: poses[i] for i in alive}, names, camera_of, dict(rec.cameras), keys).write(str(out / "start"))
    shutil.rmtree(out / "points")
    (out / "points").mkdir()
    colmap("point_triangulator", *tri, "--input_path", out / "start", "--output_path", out / "points")
    colmap("bundle_adjuster", "--input_path", out / "points", "--output_path", out / "final", *ba)
    rec = pycolmap.Reconstruction(str(out / "final"))
    report.update(images=len(rec.images), points=len(rec.points3D), error_px=round(rec.compute_mean_reprojection_error(), 3))
    (out / "join_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
