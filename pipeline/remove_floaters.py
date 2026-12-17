"""Remove floating splats using what the cameras saw through.

Usage: python pipeline/remove_floaters.py in.ply config.json <colmap_sparse_dir> out.ply [--voxel 0.10] [--rays 6]

A floater is a blurry splat hanging in mid-air, usually near where the camera walked. Opacity and size filters cannot tell it
from a real thin object, but the camera can: every camera-to-point ray of the structure-from-motion model passed through the
space in between, so that space is empty. A voxel that many rays crossed, with no structure point in or next to it, cannot
hold a surface; any splat centred in such a voxel is dropped. Surfaces are safe because the rays stop short of the points
(and their neighbouring voxels are protected).

Everything is in the viewer's frame (metres, floor at y = 0), the same frame as build_navgrid.py.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_levels  # noqa: E402
from build_navgrid import frame_transform, load_sparse  # noqa: E402


def voxel_index(p: np.ndarray, origin: np.ndarray, size: float) -> np.ndarray:
    return np.floor((p - origin) / size).astype(np.int64)


REACH = np.array([6.0, 3.0, 6.0])     # metres around the filmed path where floaters can matter (x, y, z)


def carve_voxels(sparse: dict, origin: np.ndarray, shape: tuple, size: float, stop: float = 0.15, max_rays: int = 300000,
                 max_len: float = 12.0) -> np.ndarray:
    """Count camera-to-point rays through every voxel (the last `stop` metres before each point are left alone).
    Only the first `max_len` metres of a ray are followed, so one stray far point cannot coarsen all the others."""
    rng = np.random.default_rng(1)
    A = np.concatenate([np.repeat(c[None], len(P), 0) for c, P in sparse["rays"]])
    B = np.concatenate([P for _, P in sparse["rays"]])
    if len(A) > max_rays:
        pick = rng.choice(len(A), max_rays, replace=False)
        A, B = A[pick], B[pick]
    d = B - A
    length = np.linalg.norm(d, axis=1)
    keep = length > stop * 2
    A, d, length = A[keep], d[keep], length[keep]
    count = np.zeros(shape, np.int32)
    unit = d / length[:, None]
    reach = np.minimum(length, max_len)
    steps = int(np.clip(reach.max() / (size * 0.8), 8, 600))
    for k in range(steps):
        along = reach * ((k + 0.5) / steps)
        use = along < length - stop
        idx = voxel_index(A[use] + unit[use] * along[use, None], origin, size)
        ok = np.all((idx >= 0) & (idx < np.array(shape)), axis=1)
        np.add.at(count, (idx[ok, 0], idx[ok, 1], idx[ok, 2]), 1)
    return count


def find_floaters(centers: np.ndarray, sparse: dict, size: float = 0.10, min_rays: int = 6) -> tuple[np.ndarray, dict]:
    """Boolean mask of splats to drop, plus a few numbers about the decision."""
    everything_lo = np.minimum(centers.min(0), sparse["pts"].min(0)) - 1.0
    everything_hi = np.maximum(centers.max(0), sparse["pts"].max(0)) + 1.0
    cams = sparse["cams"] if "cams" in sparse else np.array([c for c, _ in sparse["rays"]])
    lo = np.maximum(everything_lo, cams.min(0) - REACH)            # outliers far away must not blow up the grid
    hi = np.minimum(everything_hi, cams.max(0) + REACH)
    shape = tuple(np.ceil((hi - lo) / size).astype(int))
    if np.prod(shape, dtype=np.float64) > 4e8:
        raise SystemExit(f"voxel grid {shape} is too large for this machine; raise --voxel")
    rays = carve_voxels(sparse, lo, shape, size)
    surface = np.zeros(shape, np.int32)
    pi = voxel_index(sparse["pts"], lo, size)
    ok = np.all((pi >= 0) & (pi < np.array(shape)), axis=1)
    np.add.at(surface, (pi[ok, 0], pi[ok, 1], pi[ok, 2]), 1)
    protected = np.zeros(shape, bool)                      # a structure point in the voxel or any of its 26 neighbours
    nz = np.argwhere(surface > 0)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                q = nz + (dx, dy, dz)
                q = q[np.all((q >= 0) & (q < np.array(shape)), axis=1)]
                protected[q[:, 0], q[:, 1], q[:, 2]] = True
    ci = voxel_index(centers, lo, size)
    inside = np.all((ci >= 0) & (ci < np.array(shape)), axis=1)
    floater = np.zeros(len(centers), bool)
    c = ci[inside]
    floater[inside] = (rays[c[:, 0], c[:, 1], c[:, 2]] >= min_rays) & ~protected[c[:, 0], c[:, 1], c[:, 2]]
    return floater, {"voxel_m": size, "min_rays": min_rays, "crossed_voxels": int((rays >= min_rays).sum()), "protected_voxels": int(protected.sum())}


def walked_through(centers: np.ndarray, cams: np.ndarray, radius: float = 0.32, band=(0.15, 2.05),
                   max_gap: float = 0.8, cell: float = 0.02, floor: np.ndarray | None = None) -> np.ndarray:
    """Splats inside the space the camera physically walked through (filming order). Nothing can be there, so this removes
    for example a door that stood closed in some shots and was open when walked through. Only the body-height band is
    cleared and only within `radius` of the path; positions further apart than `max_gap` are not joined.
    `floor` gives the floor height under each camera when the floor is not flat: the band is then measured from there, so
    the steps and the stage that were walked on are kept."""
    if len(cams) < 2 or radius <= 0:
        return np.zeros(len(centers), bool)
    if floor is not None:
        return walked_through_levels(centers, cams, floor, radius, band, max_gap)
    xz = cams[:, [0, 2]]
    samples = [xz[:1]]
    for a, b in zip(xz[:-1], xz[1:]):
        gap = float(np.linalg.norm(b - a))
        if gap <= max_gap:
            n = max(1, int(np.ceil(gap / cell)))
            samples.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
        else:
            samples.append(b[None])
    path = np.concatenate(samples)
    reach = int(np.ceil(radius / cell))
    offsets = np.array([(i, j) for i in range(-reach, reach + 1) for j in range(-reach, reach + 1)
                        if (i * i + j * j) * cell * cell <= radius * radius])
    origin = path.min(0) - radius - cell
    keys = np.unique(np.floor((path - origin) / cell).astype(np.int64), axis=0)
    size = np.floor((path.max(0) + radius + cell - origin) / cell).astype(np.int64) + 2
    mask = np.zeros(tuple(size), bool)
    for off in offsets:
        q = keys + off
        mask[q[:, 0], q[:, 1]] = True
    idx = np.floor((centers[:, [0, 2]] - origin) / cell).astype(np.int64)
    inside = np.all((idx >= 0) & (idx < size), axis=1) & (centers[:, 1] > band[0]) & (centers[:, 1] < band[1])
    out = np.zeros(len(centers), bool)
    out[inside] = mask[idx[inside, 0], idx[inside, 1]]
    return out


def on_structure(centers: np.ndarray, pts: np.ndarray, size: float = 0.07) -> np.ndarray:
    """Splats with a solved surface point in their own small voxel or next to it: something real was seen there.

    Someone who squeezes between seats passes closer to them than a door is wide; without this the seats beside the path
    are cleared together with the haze."""
    lo = pts.min(0) - 2 * size
    key = lambda q: (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
    cells = np.unique(np.floor((pts - lo) / size).astype(np.int64), axis=0)
    around = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)])
    known = np.unique(key((cells[:, None] + around[None] + 1).reshape(-1, 3)))
    mine = np.floor((centers - lo) / size).astype(np.int64) + 1
    valid = np.all((mine >= 0) & (mine < 2 ** 21), axis=1)
    out = np.zeros(len(centers), bool)
    out[valid] = np.isin(key(mine[valid]), known)
    return out


def walked_through_levels(centers, cams, floor, radius, band, max_gap, cell: float = 0.02) -> np.ndarray:
    """walked_through for a floor that rises and falls. A splat goes only if it is in the body band of every stretch of
    path close to it, so a step that one stretch stands on is never cleared by the next stretch lower down."""
    path = floor_levels.dense_path(cams, floor, cell, max_gap)
    origin = path[:, [0, 2]].min(0) - radius - cell
    size = np.floor((path[:, [0, 2]].max(0) + radius + cell - origin) / cell).astype(np.int64) + 2
    lowest, highest = np.full(tuple(size), np.inf), np.full(tuple(size), -np.inf)      # floor heights of the path near each cell
    at = np.floor((path[:, [0, 2]] - origin) / cell).astype(np.int64)
    reach = int(np.ceil(radius / cell))
    for i in range(-reach, reach + 1):
        for j in range(-reach, reach + 1):
            if (i * i + j * j) * cell * cell <= radius * radius:
                np.minimum.at(lowest, (at[:, 0] + i, at[:, 1] + j), path[:, 1])
                np.maximum.at(highest, (at[:, 0] + i, at[:, 1] + j), path[:, 1])
    idx = np.floor((centers[:, [0, 2]] - origin) / cell).astype(np.int64)
    inside = np.all((idx >= 0) & (idx < size), axis=1)
    out = np.zeros(len(centers), bool)
    ix, iz, y = idx[inside, 0], idx[inside, 1], centers[inside, 1]
    out[inside] = (y > highest[ix, iz] + band[0]) & (y < lowest[ix, iz] + band[1]) & np.isfinite(lowest[ix, iz])
    return out


def main() -> None:
    from plyfile import PlyData, PlyElement

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ply", type=Path); ap.add_argument("config", type=Path); ap.add_argument("sparse", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--voxel", type=float, default=0.10, help="voxel size in metres")
    ap.add_argument("--rays", type=int, default=6, help="rays that must cross a voxel for it to count as empty")
    ap.add_argument("--path-radius", type=float, default=0.32, help="metres around the walked camera path that are empty (0 = off)")
    ap.add_argument("--keep-structure", action="store_true", help="on the walked path, keep what solved surface points confirm (rows of seats, narrow places)")
    ap.add_argument("--levels", action="store_true", help="the floor has steps or different heights (see floor_levels.py)")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()

    cfg = json.loads(args.config.read_text())
    s, R, off = frame_transform(cfg)
    ply = PlyData.read(str(args.ply))
    v = ply["vertex"].data
    mu = np.stack([v["x"], v["y"], v["z"]], 1).astype(np.float64)
    centers = s * mu @ R.T + off
    sparse = load_sparse(args.sparse, cfg)
    floater, info = find_floaters(centers, sparse, args.voxel, args.rays)
    floor = None
    if args.levels:
        floor, measured = floor_levels.path_floor(sparse["cams"], centers[v["opacity"] > -0.85])   # opacity above 0.3
        info.update(levels=measured)
    walked = walked_through(centers, sparse["cams"], args.path_radius, floor=floor)
    if args.keep_structure:
        walked &= ~on_structure(centers, sparse["pts"])
    info.update(keep_structure=args.keep_structure, path_radius_m=args.path_radius, removed_on_walked_path=int((walked & ~floater).sum()))
    floater |= walked
    kept = v[~floater]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    PlyData([PlyElement.describe(kept, "vertex")], text=False).write(str(args.out))
    report = {**info, "splats_in": int(len(v)), "removed": int(floater.sum()), "removed_pct": round(100 * float(floater.mean()), 2), "splats_out": int(len(kept))}
    print(json.dumps(report))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
