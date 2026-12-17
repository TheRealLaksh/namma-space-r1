"""Region-aware clean-up of a trained splat model: each part of the venue gets its own techniques and strengths.

Usage: python pipeline/zone_clean.py in.ply docs/zones_venue3_clean.json config.json <colmap sparse dir> out.ply
           [--nav nav.json] [--report report.json] [--removed removed.npy] [--holdout-every 0]

Why zones: the haze is not the same everywhere. Plain white walls and glass grow thin vertical "needles" (long, faint
splats that smear the wall when seen from a new angle); seats have real thin edges that look the same to a simple filter;
the shiny lobby floor grows a mirror world below the floor; near the walked path big soft blobs hang in the air. One
global filter strong enough for the walls deletes armrests, one gentle enough for the seats leaves the walls streaky.

Every splat is put in the first zone of docs/zones_venue3_clean.json whose selector it matches (room polygon, height above
the local floor or absolute height, distance to the room edge, seat cells of the walking map, near a point). Each zone
lists the techniques that run there and how strong they are:

  min_opacity   drop splats fainter than this.
  needle        drop long thin faint splats: elongation (longest / middle axis) above max(elong, the zone's own `pct`
                percentile), longest axis above `min_len` metres, opacity below `max_opacity`.
  blob          drop soft splats whose longest axis is larger than `k` times the distance to the nearest filming
                position (they fill a big part of the picture wherever the visitor stands), opacity below `max_opacity`.
  isolated      drop small splats (longest axis below `max_len`, default `voxel`) with fewer than `min_neighbours` other
                splats (opacity > 0.05) in the 3 x 3 x 3 voxels of `voxel` metres around them (statistical outlier
                removal). Big splats are left alone: a smooth floor or wall is drawn with few big splats.
  visibility    drop splats that fewer than `min_any` training cameras had in their picture within `far` metres, or fewer
                than `min_near` within `near` metres (cameras counted by frustum, occlusion ignored). Only splats smaller
                than `max_len` (default 0.1 m): a big splat centred outside every picture can still cover part of them.
  below_floor   drop splats more than this many metres below the local floor (mirror images in a shiny floor).
  near_path     drop faint splats within `radius` metres of the walked path at body height (`band` above the floor).

Safety rules for every zone: splats with opacity >= `protect_opacity` (top of the file) are never removed except by
below_floor, and isolated / blob / visibility / near_path never remove a splat that sits on a solved structure point
(the SfM points: seat backs, rails, the truss). The program is deterministic and has no random step.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_navgrid import frame_transform, rle_decode  # noqa: E402
from remove_floaters import on_structure, walked_through  # noqa: E402

TECHNIQUES = ("min_opacity", "needle", "blob", "isolated", "visibility", "below_floor", "near_path")


# ------------------------------------------------------------------ geometry helpers

def in_polygon(x: np.ndarray, z: np.ndarray, poly) -> np.ndarray:
    """Even-odd test of points (x, z) against a polygon [[x, z], ...]."""
    poly = np.asarray(poly, float)
    inside = np.zeros(len(x), bool)
    for (xa, za), (xb, zb) in zip(poly, np.roll(poly, -1, 0)):
        crosses = (za > z) != (zb > z)
        inside ^= crosses & (x < (xb - xa) * (z - za) / np.where(zb == za, 1e-12, zb - za) + xa)
    return inside


def edge_distance(x: np.ndarray, z: np.ndarray, poly) -> np.ndarray:
    """Distance in metres from (x, z) to the nearest edge of the polygon."""
    poly = np.asarray(poly, float)
    best = np.full(len(x), np.inf)
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        d = b - a
        t = np.clip(((x - a[0]) * d[0] + (z - a[1]) * d[1]) / max(float(d @ d), 1e-12), 0, 1)
        best = np.minimum(best, np.hypot(x - (a[0] + t * d[0]), z - (a[1] + t * d[1])))
    return best


def voxel_keys(p: np.ndarray, size: float, origin: np.ndarray) -> np.ndarray:
    q = np.floor((p - origin) / size).astype(np.int64) + 1
    return (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]


def neighbour_counts(p: np.ndarray, weight_mask: np.ndarray, size: float) -> np.ndarray:
    """For every point, how many points of `weight_mask` lie in its voxel and the 26 around it (itself excluded).
    Counted once per occupied voxel and spread back to the points."""
    origin = p.min(0) - 2 * size
    keys = voxel_keys(p, size, origin)
    vox, inv = np.unique(keys, return_inverse=True)
    counts = np.bincount(inv.ravel(), weights=weight_mask, minlength=len(vox)).astype(np.int64)
    total = np.zeros(len(vox), np.int64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                k = vox + ((dx << 42) + (dy << 21) + dz)
                at = np.minimum(np.searchsorted(vox, k), len(vox) - 1)
                total += np.where(vox[at] == k, counts[at], 0)
    return total[inv.ravel()] - weight_mask.astype(np.int64)


# ------------------------------------------------------------------ cameras

def load_cameras(sparse_dir: Path, cfg: dict, holdout_every: int = 0) -> dict:
    """Training cameras in the viewer frame: centres, world-to-camera rotations, tan of half the field of view,
    plus the solved structure points. Every `holdout_every`-th frame (Brush's held-out split) is left out."""
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse_dir))
    s, F, off = frame_transform(cfg)
    ims = sorted(rec.images.values(), key=lambda i: i.name)
    if holdout_every:
        ims = [im for k, im in enumerate(ims) if k % holdout_every != 0]
    centres, rots, tans = [], [], []
    for im in ims:
        pose = im.cam_from_world() if callable(im.cam_from_world) else im.cam_from_world
        R = np.asarray(pose.rotation.matrix())
        cam = rec.cameras[im.camera_id]
        fx, fy = cam.focal_length_x, cam.focal_length_y
        centres.append(s * np.asarray(im.projection_center()) @ F.T + off)
        rots.append(R @ F.T)                          # viewer-frame direction -> camera axes (uniform scale drops out)
        tans.append((cam.width / 2 / fx, cam.height / 2 / fy))
    pts = s * np.array([p.xyz for p in rec.points3D.values()]) @ F.T + off
    return {"c": np.array(centres), "R": np.array(rots), "tan": np.array(tans), "pts": pts, "names": [im.name for im in ims]}


def frustum_counts(p: np.ndarray, cams: dict, near: float, far: float, every: int = 3, chunk: int = 4000) -> tuple[np.ndarray, np.ndarray]:
    """(cameras that had p in their picture within `near` metres, ... within `far` metres). Occlusion is ignored."""
    C, R, T = cams["c"][::every], cams["R"][::every].astype(np.float32), cams["tan"][::every].astype(np.float32)
    n_near = np.zeros(len(p), np.int32)
    n_far = np.zeros(len(p), np.int32)
    for i in range(0, len(p), chunk):
        d = (p[i:i + chunk][None] - C[:, None]).astype(np.float32)             # cams x pts x 3
        q = np.einsum("cij,cpj->cpi", R, d)
        z = q[..., 2]
        seen = (z > 0.1) & (np.abs(q[..., 0]) < T[:, 0:1] * z) & (np.abs(q[..., 1]) < T[:, 1:2] * z)
        n_near[i:i + chunk] = (seen & (z < near)).sum(0) * every
        n_far[i:i + chunk] = (seen & (z < far)).sum(0) * every
    return n_near, n_far


def nearest_camera(p: np.ndarray, centres: np.ndarray, chunk: int = 4000) -> np.ndarray:
    out = np.empty(len(p))
    C = centres.astype(np.float32)
    for i in range(0, len(p), chunk):
        d = p[i:i + chunk, None].astype(np.float32) - C[None]
        out[i:i + chunk] = np.sqrt((d * d).sum(-1)).min(1)
    return out


def per_voxel(p: np.ndarray, size: float, fn):
    """Runs fn on the centres of the occupied voxels and spreads the result back to the points."""
    origin = p.min(0) - size
    q = np.floor((p - origin) / size).astype(np.int64)
    uq, inv = np.unique(q, axis=0, return_inverse=True)
    res = fn(origin + (uq + 0.5) * size)
    inv = inv.ravel()
    return tuple(r[inv] for r in res) if isinstance(res, tuple) else res[inv]


# ------------------------------------------------------------------ zones

def assign_zones(c: np.ndarray, hab: np.ndarray, seat_cell: np.ndarray, spec: dict) -> np.ndarray:
    """Index of the first zone whose selector matches each splat (len(zones) = no zone, left alone)."""
    rooms = spec["rooms"]
    zone = np.full(len(c), len(spec["zones"]), np.int16)
    free = np.ones(len(c), bool)
    x, y, z = c[:, 0], c[:, 1], c[:, 2]
    inside = {rid: in_polygon(x, z, poly) for rid, poly in rooms.items()}      # each room tested once
    for k, zd in enumerate(spec["zones"]):
        sel = zd["select"]
        m = free.copy()
        if "rooms" in sel:
            r = np.zeros(len(c), bool)
            for rid in sel["rooms"]:
                r |= inside[rid]
            m &= r
        if "not_rooms" in sel:
            for rid in sel["not_rooms"]:
                m &= ~inside[rid]
        if "near" in sel:
            r = np.zeros(len(c), bool)
            for px, pz in sel["near"]["points"]:
                r |= np.hypot(x - px, z - pz) < sel["near"]["radius"]
            m &= r
        for key, arr in (("y_abs", y), ("hab", hab), ("x", x), ("z", z)):
            if key in sel:
                lo, hi = sel[key]
                m &= (arr >= lo) & (arr < hi)
        if "edge" in sel:
            lo, hi = sel["edge"]
            idx = np.flatnonzero(m)                                          # only the candidates still left
            d = np.full(len(idx), np.inf)
            for rid in sel.get("edge_rooms", sel.get("rooms", [])):
                d = np.minimum(d, edge_distance(x[idx], z[idx], rooms[rid]))
            m[idx] = (d >= lo) & (d < hi)
        if sel.get("seat_cells"):
            m &= seat_cell
        zone[m] = k
        free &= ~m
    return zone


def main() -> None:
    from plyfile import PlyData, PlyElement

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path); ap.add_argument("zones", type=Path); ap.add_argument("config", type=Path)
    ap.add_argument("sparse", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--nav", type=Path, default=None, help="walking map with floorCm (default: nav.json next to config)")
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--removed", type=Path, default=None, help="save the zone of every removed splat (-1 = kept) as .npy")
    ap.add_argument("--holdout-every", type=int, default=0, help="leave every n-th frame out of the cameras (for honest held-out scores)")
    ap.add_argument("--zones-only", default="", help="comma-separated zone ids to clean (default: all), for testing")
    ap.add_argument("--only", default="", help="comma-separated techniques to run (default: all the zones file lists), for testing one at a time")
    args = ap.parse_args()
    t0 = time.time()

    spec = json.loads(args.zones.read_text())
    if args.zones_only:
        for zd in spec["zones"]:
            if zd["id"] not in args.zones_only.split(","):
                zd["clean"] = None
    if args.only:
        keep = set(args.only.split(","))
        for zd in spec["zones"]:
            if zd.get("clean"):
                zd["clean"] = {k: x for k, x in zd["clean"].items() if k in keep}
    cfg = json.loads(args.config.read_text())
    nav = json.loads((args.nav or args.config.parent / "nav.json").read_text())
    s, R, off = frame_transform(cfg)
    ply = PlyData.read(str(args.ply))
    v = ply["vertex"].data
    c = s * np.stack([v["x"], v["y"], v["z"]], 1).astype(np.float64) @ R.T + off
    op = 1 / (1 + np.exp(-v["opacity"].astype(np.float64)))
    ax = np.sort(np.exp(np.stack([v["scale_0"], v["scale_1"], v["scale_2"]], 1).astype(np.float64)) * s, 1)
    elong = ax[:, 2] / np.maximum(ax[:, 1], 1e-9)

    w, h = nav["size"]; res = nav["res"]; x0, z0 = nav["origin"]
    floor = rle_decode(nav["floorCm"], (h, w), np.int32) / 100.0
    state = rle_decode(nav["cells"], (h, w), np.uint8)
    ix = ((c[:, 0] - x0) / res).astype(np.int64); iz = ((c[:, 2] - z0) / res).astype(np.int64)
    on_map = (ix >= 0) & (ix < w) & (iz >= 0) & (iz < h)
    ixc, izc = np.clip(ix, 0, w - 1), np.clip(iz, 0, h - 1)
    hab = c[:, 1] - np.where(on_map, floor[izc, ixc], 0.0)
    seat_cell = on_map & (state[izc, ixc] == nav["states"]["occupied"])

    zone = assign_zones(c, hab, seat_cell, spec)
    cams = load_cameras(args.sparse, cfg, args.holdout_every)
    print(f"{len(v)} splats, {len(cams['c'])} training cameras, zones assigned in {time.time() - t0:.0f} s", flush=True)

    needs = {t for zd in spec["zones"] for t in (zd.get("clean") or {})}
    print(f"structure points: {len(cams['pts'])}", flush=True)
    structure = on_structure(c, cams["pts"]) if needs & {"isolated", "blob", "visibility", "near_path"} else np.zeros(len(c), bool)
    vg = spec.get("voxel_visibility", 0.2)
    using = lambda tech: np.isin(zone, [k for k, zd in enumerate(spec["zones"]) if tech in (zd.get("clean") or {})])
    dcam = np.full(len(c), np.inf)
    n_near = np.zeros(len(c), np.int32); n_far = np.zeros(len(c), np.int32)
    if "blob" in needs:                                # only for the splats of zones that use it
        sub = using("blob")
        dcam[sub] = per_voxel(c[sub], vg, lambda p: nearest_camera(p, cams["c"][::2]))
    if "visibility" in needs:
        vis = [zd["clean"]["visibility"] for zd in spec["zones"] if "visibility" in (zd.get("clean") or {})]
        sub = using("visibility")
        n_near[sub], n_far[sub] = per_voxel(c[sub], vg, lambda p: frustum_counts(p, cams, max(x.get("near", 4.0) for x in vis),
                                                                                  max(x.get("far", 20.0) for x in vis)))
    print(f"camera distances and visibility in {time.time() - t0:.0f} s", flush=True)
    walk_floor = None
    if "near_path" in needs:
        cix = np.clip(((cams["c"][:, 0] - x0) / res).astype(np.int64), 0, w - 1)
        ciz = np.clip(((cams["c"][:, 2] - z0) / res).astype(np.int64), 0, h - 1)
        walk_floor = floor[ciz, cix]

    neighbours: dict[float, np.ndarray] = {}
    protect = op >= spec.get("protect_opacity", 0.6)
    drop = np.zeros(len(v), bool)
    by = np.full(len(v), -1, np.int16)
    report = {"splats_in": int(len(v)), "cameras": int(len(cams["c"])), "holdout_every": args.holdout_every, "zones": {}}
    for k, zd in enumerate(spec["zones"]):
        m = zone == k
        info = {"name": zd["name"], "splats": int(m.sum()), "removed": {}, "thresholds": {}}
        cl = zd.get("clean") or {}
        if m.any():
            info["stats"] = {"opacity_p10_p50": np.percentile(op[m], [10, 50]).round(4).tolist(),
                             "elongation_p50_p90_p99": np.percentile(elong[m], [50, 90, 99]).round(1).tolist(),
                             "longest_axis_m_p50_p99": np.percentile(ax[m, 2], [50, 99]).round(3).tolist()}
        mine = np.zeros(len(v), bool)
        for tech in TECHNIQUES:
            if tech not in cl or not m.any():
                continue
            p = cl[tech]
            if tech == "min_opacity":
                hit = m & (op < p)
            elif tech == "needle":
                long_ = m & (ax[:, 2] > p.get("min_len", 0.03))
                thr = max(p["elong"], float(np.percentile(elong[long_], p["pct"]))) if long_.any() else p["elong"]
                info["thresholds"]["needle_elong"] = round(thr, 1)
                hit = long_ & (elong > thr) & (op < p["max_opacity"])
            elif tech == "blob":
                hit = m & (ax[:, 2] > p["k"] * np.maximum(dcam, 0.05)) & (op < p["max_opacity"]) & ~structure
            elif tech == "isolated":
                # the neighbourhood is counted over all splats, not only the zone's own; one count per voxel size
                if p["voxel"] not in neighbours:
                    neighbours[p["voxel"]] = neighbour_counts(c, op > 0.05, p["voxel"])
                # only small splats: a big flat splat of a smooth floor or wall has few neighbours and is real
                hit = m & (neighbours[p["voxel"]] < p["min_neighbours"]) & (ax[:, 2] < p.get("max_len", p["voxel"])) & ~structure
            elif tech == "visibility":
                # by centre only, so only small splats: a big splat centred out of every picture can still cover them
                hit = m & ((n_far < p.get("min_any", 0)) | (n_near < p.get("min_near", 0))) & (ax[:, 2] < p.get("max_len", 0.1)) & ~structure
            elif tech == "below_floor":
                hit = m & on_map & (hab < -p)
            elif tech == "near_path":
                band = tuple(p.get("band", (0.4, 2.0)))
                hit = m & (op < p["max_opacity"]) & ~structure
                idx = np.flatnonzero(hit)
                hit[idx] = walked_through(c[idx], cams["c"], p["radius"], band=band, floor=walk_floor)
            if tech != "below_floor":
                hit &= ~protect
            info["removed"][tech] = int((hit & ~mine).sum())
            mine |= hit
        info["removed_total"] = int(mine.sum())
        info["removed_pct"] = round(100 * float(mine.sum()) / max(1, int(m.sum())), 2)
        report["zones"][zd["id"]] = info
        drop |= mine
        by[mine] = k
        print(f"  {zd['id']:<16} {int(m.sum()):>9} splats  -{int(mine.sum()):>7} ({info['removed_pct']:.1f} %)  {info['removed']}", flush=True)
    report["unzoned"] = int((zone == len(spec["zones"])).sum())
    kept = v[~drop]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    PlyData([PlyElement.describe(kept, "vertex")], text=False).write(str(args.out))
    report.update(removed=int(drop.sum()), removed_pct=round(100 * float(drop.mean()), 2), splats_out=int(len(kept)),
                  seconds=round(time.time() - t0, 1))
    print(json.dumps({k: report[k] for k in ("splats_in", "removed", "removed_pct", "splats_out", "seconds")}))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))
    if args.removed:
        np.save(args.removed, by)


if __name__ == "__main__":
    main()
