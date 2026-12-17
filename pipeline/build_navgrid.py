"""Step 7 (Round 2): turn the cleaned Gaussian splat into a walkable navigation grid.

Usage:
  python pipeline/build_navgrid.py viewer/assets/scene.ply viewer/assets/config.json viewer/assets/nav.json \
      [--sparse data/work/brush_dataset/sparse/0] [--res 0.05] [--radius 0.25] [--report docs/nav_report.json] [--png docs/figs/navgrid.png]

A Gaussian splat has no collision geometry, so we derive it. Three kinds of evidence are combined
into a 2D grid whose cells are UNKNOWN, FREE or OCCUPIED:

  1. Obstacles: every splat is sliced analytically by horizontal planes inside the walking band
     (floor + 12 cm up to head height, 10 cm apart, as in NavGSim). The slice of a 3D Gaussian is a 2D Gaussian
     (conditional distribution), deposited into the grid with its mass conserved. A cell is occupied
     when enough slices of the band are covered (so a lone floater does not become a wall).
  2. Free space: the filmed camera path (a person stood there, so it is walkable) and the camera-to-point
     rays of the structure-from-motion model (visibility carving). Floor-level splats count as observed floor.
  3. Everything never observed stays UNKNOWN and the planner treats it as blocked.

The occupancy threshold is chosen from the data, not guessed: it is the value that best separates cells holding
structure-from-motion surface points from cells the camera rays prove empty (Youden's J). Cells many rays crossed are then
forced free, which removes the floaters a sensitive threshold lets in. Without a model it falls back to keeping the
thin walked path unblocked, and without a path to a fixed default.

Frame (same as the viewer): metres, y up, floor at y = 0, x/z horizontal, grid index (ix, iz) = ((x - x0) / res, (z - z0) / res).

With --levels the floor may rise and fall (steps, a stage): every cell gets its own floor height (see floor_levels.py), the
walking band is measured from that height, and an edge too tall to step over is blocked. y = 0 is then the lowest floor.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_levels as fl  # noqa: E402
from make_config import euler_xyz_to_rotation  # noqa: E402

UNKNOWN, FREE, OCCUPIED = 0, 1, 2
VERSION = 1


# ------------------------------------------------------------------ loading

def load_splat(ply_path: Path, cfg: dict) -> dict:
    """Read a (cleaned) Brush/3DGS .ply and move every Gaussian into the viewer frame."""
    from plyfile import PlyData

    v = PlyData.read(str(ply_path))["vertex"].data
    names = set(v.dtype.names)
    need = {"x", "y", "z", "opacity", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"}
    if not need <= names:
        raise SystemExit(f"{ply_path} is not a 3DGS .ply (missing {sorted(need - names)})")
    mu = np.stack([v["x"], v["y"], v["z"]], 1).astype(np.float64)
    alpha = 1.0 / (1.0 + np.exp(-v["opacity"].astype(np.float64)))
    scale = np.exp(np.stack([v["scale_0"], v["scale_1"], v["scale_2"]], 1).astype(np.float64))
    q = np.stack([v["rot_0"], v["rot_1"], v["rot_2"], v["rot_3"]], 1).astype(np.float64)
    return to_viewer_frame(mu, scale, q, alpha, cfg)


def quat_to_rot(q: np.ndarray) -> np.ndarray:
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    R = np.empty((len(q), 3, 3))
    R[:, 0, 0] = 1 - 2 * (y * y + z * z); R[:, 0, 1] = 2 * (x * y - w * z); R[:, 0, 2] = 2 * (x * z + w * y)
    R[:, 1, 0] = 2 * (x * y + w * z); R[:, 1, 1] = 1 - 2 * (x * x + z * z); R[:, 1, 2] = 2 * (y * z - w * x)
    R[:, 2, 0] = 2 * (x * z - w * y); R[:, 2, 1] = 2 * (y * z + w * x); R[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def frame_transform(cfg: dict) -> tuple[float, np.ndarray, np.ndarray]:
    """(scale, rotation matrix, offset) of config.json: viewer point = scale * Rot @ model point + offset.
    The rotation is the config's Euler angles in the viewer's own order, so the grid and the 3D scene always agree
    (an upright COLMAP frame is the 180 degree turn about X, diag(1, -1, -1))."""
    return float(cfg["scale"]), euler_xyz_to_rotation(cfg["rotation"]), np.asarray(cfg["offset"], float)


def to_viewer_frame(mu, scale, q, alpha, cfg) -> dict:
    """Model frame (COLMAP) -> viewer frame for every Gaussian: its centre and its covariance."""
    s, F, off = frame_transform(cfg)
    mu_v = s * mu @ F.T + off
    R = quat_to_rot(q)
    M = s * F                                  # linear part of the transform
    A = np.einsum("ij,njk->nik", M, R)         # M R
    cov = np.einsum("nij,nj,nkj->nik", A, scale ** 2, A)   # M R S^2 R^T M^T
    return {"mu": mu_v, "cov": cov, "alpha": alpha}


# ------------------------------------------------------------------ evidence 1: sliced splats

def slice_coverage(splat: dict, heights: np.ndarray, grid: dict, chunk: int = 60000) -> np.ndarray:
    """Return coverage[h, iz, ix]: alpha-weighted fraction of each cell covered by the Gaussians' horizontal slice at height h.

    The conditional 2D Gaussian of a 3D Gaussian at y = h has mean mu_xz + S_xz,y (h - mu_y) / S_yy,
    covariance S_xz,xz - S_xz,y S_y,xz / S_yy and amplitude exp(-(h - mu_y)^2 / (2 S_yy)).
    Mass is conserved when the footprint is rasterised: each slice is blurred by the cell size
    (cov + (res/2)^2 I) and rescaled so the integral over the cells equals the true footprint area.
    """
    res, x0, z0, W, H = grid["res"], grid["x0"], grid["z0"], grid["w"], grid["h"]
    out = np.zeros((len(heights), H, W), np.float32)
    mu, cov, alpha = splat["mu"], splat["cov"], splat["alpha"]
    syy = np.maximum(cov[:, 1, 1], 1e-10)
    sig_y = np.sqrt(syy)
    sxy = cov[:, [0, 2], 1]                    # (n, 2) cross covariance of (x, z) with y
    cxz = cov[:, [0, 2]][:, :, [0, 2]]         # (n, 2, 2) covariance of (x, z)
    cond = cxz - sxy[:, :, None] * sxy[:, None, :] / syy[:, None, None]
    half = (res / 2.0) ** 2
    eff = cond + half * np.eye(2)[None]
    det_c = np.maximum(cond[:, 0, 0] * cond[:, 1, 1] - cond[:, 0, 1] ** 2, 1e-12)
    det_e = eff[:, 0, 0] * eff[:, 1, 1] - eff[:, 0, 1] ** 2
    inv = np.stack([eff[:, 1, 1], -eff[:, 0, 1], -eff[:, 0, 1], eff[:, 0, 0]], 1).reshape(-1, 2, 2) / det_e[:, None, None]
    # coverage of a cell by the splat footprint: alpha * amp * 2 pi sqrt(det_c) / res^2 spread by the blurred gaussian
    mass_scale = alpha * (2 * np.pi * np.sqrt(det_c)) / (res * res)
    peak_norm = 1.0 / (2 * np.pi * np.sqrt(det_e))              # density peak of the blurred footprint
    K = 3                                                         # window radius in cells (blur >= res/2 keeps tails small)
    sxx = np.sqrt(eff[:, 0, 0]); szz = np.sqrt(eff[:, 1, 1])
    for hi, h in enumerate(heights):
        dy = h - mu[:, 1]
        near = np.abs(dy) < 2.5 * sig_y
        idx = np.nonzero(near)[0]
        for c0 in range(0, len(idx), chunk):
            ii = idx[c0:c0 + chunk]
            amp = np.exp(-0.5 * dy[ii] ** 2 / syy[ii])
            m = mu[ii][:, [0, 2]] + sxy[ii] * (dy[ii] / syy[ii])[:, None]
            w = mass_scale[ii] * amp * peak_norm[ii] * res * res    # peak coverage per cell
            # window radius from the footprint's own size, capped
            rad = np.minimum(np.ceil(2.5 * np.maximum(sxx[ii], szz[ii]) / res).astype(int), K)
            cx = np.floor((m[:, 0] - x0) / res).astype(int)
            cz = np.floor((m[:, 1] - z0) / res).astype(int)
            for dz in range(-K, K + 1):
                for dx in range(-K, K + 1):
                    ok = (np.abs(dx) <= rad) & (np.abs(dz) <= rad)
                    if not ok.any():
                        continue
                    jx, jz = cx[ok] + dx, cz[ok] + dz
                    inside = (jx >= 0) & (jx < W) & (jz >= 0) & (jz < H)
                    if not inside.any():
                        continue
                    sel = np.nonzero(ok)[0][inside]
                    px = x0 + (cx[sel] + dx + 0.5) * res - m[sel, 0]
                    pz = z0 + (cz[sel] + dz + 0.5) * res - m[sel, 1]
                    iv = inv[ii][sel]
                    d2 = iv[:, 0, 0] * px * px + 2 * iv[:, 0, 1] * px * pz + iv[:, 1, 1] * pz * pz
                    val = w[sel] * np.exp(-0.5 * d2)
                    np.add.at(out[hi], (jz[inside], jx[inside]), val.astype(np.float32))
    return out


# ------------------------------------------------------------------ evidence 2: the filmed path and rays

def load_sparse(model_dir: Path, cfg: dict) -> dict:
    """Camera centres, viewing rays to observed points, and points, all in the viewer frame."""
    import pycolmap

    rec = pycolmap.Reconstruction(str(model_dir))
    s, F, off = frame_transform(cfg)
    to_v = lambda p: s * np.asarray(p, float) @ F.T + off
    pts_all = to_v(np.array([p.xyz for p in rec.points3D.values()]))
    lo, hi = np.percentile(pts_all[:, [0, 2]], 0.5, axis=0), np.percentile(pts_all[:, [0, 2]], 99.5, axis=0)
    margin = 0.25 * (hi - lo)
    cams, rays = [], []
    for im in sorted(rec.images.values(), key=lambda i: i.name):          # filming order, which the walked path follows
        c = to_v(im.projection_center())
        # drop cameras that drifted outside the reconstructed structure (same rule as make_config.py)
        if not np.all((c[[0, 2]] > lo - margin) & (c[[0, 2]] < hi + margin)):
            continue
        cams.append(c)
        ids = [p.point3D_id for p in im.points2D if p.has_point3D() and p.point3D_id in rec.points3D]
        if ids:
            rays.append((c, to_v(np.array([rec.points3D[i].xyz for i in ids]))))
    return {"cams": np.array(cams), "rays": rays, "pts": pts_all}


def draw_disc_path(mask: np.ndarray, pts_xz: np.ndarray, grid: dict, radius_m: float, max_gap_m: float = 1.0) -> None:
    """Paints the walked path. Two positions further apart than `max_gap_m` (a new clip, or frames that did not register)
    are not joined, so a straight line is never drawn through a wall."""
    res = grid["res"]
    ij = np.stack([(pts_xz[:, 0] - grid["x0"]) / res, (pts_xz[:, 1] - grid["z0"]) / res], 1)
    r = max(1, int(round(radius_m / res)))
    for a, b in zip(ij[:-1], ij[1:]):
        if np.linalg.norm(b - a) * res > max_gap_m:
            continue
        cv2.line(mask, tuple(np.round(a).astype(int)), tuple(np.round(b).astype(int)), 1, 2 * r + 1)
    for a in ij:
        cv2.circle(mask, tuple(np.round(a).astype(int)), r, 1, -1)


def carve_rays(count: np.ndarray, sparse: dict, grid: dict, band=(0.1, 1.8), stop=0.10, max_rays=400000, field=None) -> None:
    """Visibility carving: every camera-to-point ray that passes through a cell inside the walking band adds one to
    `count` for that cell. A cell many rays went through is free whatever the splat says about it (floaters near the
    camera are the usual culprit); the last `stop` metres before the point are left alone because that is the surface.
    `field` holds the floor height of every cell when the floor is not flat."""
    res = grid["res"]
    rng = np.random.default_rng(1)
    segs_a, segs_b = [], []
    for c, P in sparse["rays"]:
        segs_a.append(np.repeat(c[None], len(P), 0)); segs_b.append(P)
    if not segs_a:
        return
    A = np.concatenate(segs_a); B = np.concatenate(segs_b)
    if len(A) > max_rays:
        sel = rng.choice(len(A), max_rays, replace=False); A, B = A[sel], B[sel]
    d = B - A
    length = np.linalg.norm(d, axis=1)
    keep = length > 0.3
    A, B, d, length = A[keep], B[keep], d[keep], length[keep]
    n = int(np.clip(np.max(length) / (res * 0.7), 8, 400))
    for k in range(n):
        t = (k + 0.5) / n
        p = A + d * t
        at = length * t < length - stop
        yy = p[:, 1]
        use = at if field is not None else at & (yy > band[0]) & (yy < band[1])
        ix = np.floor((p[use, 0] - grid["x0"]) / res).astype(int)
        iz = np.floor((p[use, 2] - grid["z0"]) / res).astype(int)
        ok = (ix >= 0) & (ix < grid["w"]) & (iz >= 0) & (iz < grid["h"])
        if field is not None:
            ix, iz, above = ix[ok], iz[ok], yy[use][ok]
            above = above - field[iz, ix]
            ok = (above > band[0]) & (above < band[1])
        np.add.at(count, (iz[ok], ix[ok]), 1)


# ------------------------------------------------------------------ floors that rise and fall

STEP_BAND = 0.45                                               # metres: on stairs, only what stands higher than two steps blocks the way
FLOOR_SLICES = (-0.06, -0.03, 0.0, 0.03, 0.06, 0.09)   # a thin band: the estimated floor can be a few cm off


def level_slices(splat: dict, cams: np.ndarray, grid: dict, heights: np.ndarray, args) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """(floor height per cell, obstacle slices and floor slices measured from that height, what was measured)."""
    solid = splat["mu"][splat["alpha"] > 0.3]
    under, info = fl.path_floor(cams, solid)
    path = fl.dense_path(cams, under, grid["res"] / 2)
    step = fl.BIN
    first, last = np.floor(path[:, 1].min() / step) - 3, np.ceil((path[:, 1].max() + heights[-1]) / step) + 2
    levels = np.arange(first, last + 1) * step
    print(f"floor between {path[:, 1].min():.2f} and {path[:, 1].max():.2f} m, phone carried at {info['phone_height_m']} m"
          f"{'' if info['phone_height_measured'] else ' (assumed)'}; slicing {len(levels)} heights")
    stack = slice_coverage(splat, levels, grid)

    def at(height):                                             # coverage per cell at a height given per cell or for all
        k = np.clip(np.round((np.asarray(height) - levels[0]) / step).astype(int), 0, len(levels) - 1)
        return np.take_along_axis(stack, np.broadcast_to(k, stack.shape[1:])[None], 0)[0]

    field = fl.floor_field(path, grid, surface=lambda h: np.maximum(at(h), np.maximum(at(h - step), at(h + step))))
    field, info["reflection_pits_filled"] = fl.fill_pits(field, grid["res"])
    field = cv2.medianBlur(field, 5)
    cov = np.stack([at(field + h) for h in heights])
    cov[np.ix_(heights < STEP_BAND)] *= ~fl.steep(field, grid["res"])     # beside a step, low surfaces are the next treads
    floor_cov = np.max([at(field + h) for h in (-step, 0.0, step)], axis=0)
    if not 1.1 <= info["phone_height_m"] <= 1.75:
        print(f"WARNING: a carrying height of {info['phone_height_m']} m is unusual; check the scale (tape marks)")
    return field, cov, floor_cov, info


# ------------------------------------------------------------------ automatic room proposals

def propose_zones(nav: np.ndarray, grid: dict, door_width: float = 0.9, min_area: float = 1.5) -> list[dict]:
    """Split the walkable area into rooms: the places a person can stand well away from walls become seeds, and every
    other walkable cell joins the nearest seed by walking distance, so rooms separate at narrow doorways. The names are placeholders
    ("Zone 1"); the tagging UI renames them. Returns zones as polygons in viewer metres."""
    res = grid["res"]
    mask = nav.astype(np.uint8)
    if not mask.any():
        return []
    dist = cv2.distanceTransform(mask, cv2.DIST_L2, 5) * res
    seeds = (dist > door_width / 2 * 0.9).astype(np.uint8)           # farther from a wall than half a doorway
    n, markers = cv2.connectedComponents(seeds, connectivity=8)
    if n <= 1:
        return []
    labels = markers.astype(np.float32)
    labels[mask == 0] = 0
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while True:                                                        # multi-source growth: each cell joins the nearest seed by walking distance
        grown = cv2.dilate(labels, cross)
        new = (labels == 0) & (mask > 0) & (grown > 0)
        if not new.any():
            break
        labels[new] = grown[new]
    markers = labels.astype(np.int32)
    palette = ["#7abc7b", "#6ea8fe", "#e0a458", "#c58af9", "#f28b82", "#5fd0c1"]
    regions = {k: ((markers == k) & (mask > 0)).astype(np.uint8) for k in range(1, n)}
    regions = {k: r for k, r in regions.items() if float(r.sum()) * res * res >= min_area}
    claimed = np.zeros_like(mask)
    for r in regions.values():
        claimed |= r
    pad = int(round(0.5 / res))                                         # let a room reach the furniture and walls beside its floor
    grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1))
    zones = []
    for k, region in regions.items():
        area = float(region.sum()) * res * res
        shape = cv2.morphologyEx(region, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        shape = ((cv2.dilate(shape, grow) > 0) & ((claimed == 0) | (shape > 0))).astype(np.uint8)
        contours, _ = cv2.findContours(shape, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(contours, key=cv2.contourArea)
        approx = cv2.approxPolyDP(c, 0.12 / res, True)[:, 0, :]
        poly = [[round(grid["x0"] + (x + 0.5) * res, 3), round(grid["z0"] + (y + 0.5) * res, 3)] for x, y in approx]
        if len(poly) >= 3:
            zones.append({"id": f"zone-{len(zones) + 1}", "name": f"Zone {len(zones) + 1}", "color": palette[len(zones) % len(palette)], "area_m2": round(area, 1), "polygon": poly})
    return zones


# ------------------------------------------------------------------ assemble

def rle_encode(a: np.ndarray) -> str:
    flat = a.ravel()
    change = np.flatnonzero(np.diff(flat)) + 1
    starts = np.concatenate([[0], change]); ends = np.concatenate([change, [len(flat)]])
    return " ".join(f"{int(flat[s])}:{int(e - s)}" for s, e in zip(starts, ends))


def rle_decode(text: str, shape, kind=np.uint8) -> np.ndarray:
    out = []
    for tok in text.split():
        v, n = tok.split(":")
        out.append(np.full(int(n), int(v), kind))
    return np.concatenate(out).reshape(shape)


def make_grid(extent_xz, res: float) -> dict:
    x0, x1, z0, z1 = extent_xz
    return {"res": res, "x0": float(x0), "z0": float(z0), "w": int(np.ceil((x1 - x0) / res)), "h": int(np.ceil((z1 - z0) / res))}


TAUS = (0.04, 0.06, 0.08, 0.12, 0.16, 0.22, 0.3, 0.4, 0.55, 0.75)


def choose_threshold(cov: np.ndarray, min_slices: int, surface: np.ndarray, free: np.ndarray, taus=TAUS) -> tuple[float, dict]:
    """Pick the per-slice coverage threshold that best separates what the structure-from-motion model says is a surface
    (cells with its 3D points) from what its camera rays prove empty: maximise true-positive rate minus false-positive rate
    (Youden's J). Returns (threshold, {tpr, fpr}). The splat alone is a weak witness for thin walls, so a low threshold wins
    and the ray evidence removes the floaters it lets in."""
    best = None
    for tau in taus:
        raw = (cov > tau).sum(0) >= min_slices
        tpr, fpr = float(raw[surface].mean()), float(raw[free].mean())
        if best is None or tpr - fpr > best[0] + 1e-9:
            best = (tpr - fpr, tau, {"tpr": round(tpr, 3), "fpr": round(fpr, 3)})
    return best[1], best[2]


def build(splat: dict, sparse: dict | None, args) -> tuple[dict, dict, dict]:
    mu = splat["mu"]
    cams = sparse["cams"] if sparse else None
    core = (splat["alpha"] > 0.05)
    lo = np.percentile(mu[core][:, [0, 2]], 1, axis=0) - 0.5
    hi = np.percentile(mu[core][:, [0, 2]], 99, axis=0) + 0.5
    if cams is not None and len(cams):
        lo = np.minimum(lo, cams[:, [0, 2]].min(0) - 0.8); hi = np.maximum(hi, cams[:, [0, 2]].max(0) + 0.8)
    grid = make_grid((lo[0], hi[0], lo[1], hi[1]), args.res)
    print(f"grid {grid['w']} x {grid['h']} cells of {args.res} m ({grid['w'] * args.res:.1f} x {grid['h'] * args.res:.1f} m)")

    heights = np.arange(args.band_min, args.band_max + 1e-6, args.slice_step)
    field, level_info = None, None                                  # one floor at y = 0 unless --levels
    if args.levels:
        if cams is None or not len(cams):
            raise SystemExit("--levels needs the filmed path: pass --sparse")
        field, cov, floor_cov, level_info = level_slices(splat, cams, grid, heights, args)
    else:
        cov = slice_coverage(splat, heights, grid)                  # (nh, H, W)
        floor_cov = slice_coverage(splat, np.array(FLOOR_SLICES), grid).max(0) if args.floor_evidence else None

    # where the person physically walked: a body-width strip (forced free) and a thin core (used to calibrate)
    walked = np.zeros((grid["h"], grid["w"]), np.uint8)
    core = np.zeros_like(walked)
    if cams is not None and len(cams):
        draw_disc_path(walked, cams[:, [0, 2]], grid, 0.22)
        draw_disc_path(core, cams[:, [0, 2]], grid, 0.10)
    # evidence from the structure-from-motion model: rays that went through a cell (free) and points that sit in it (surface)
    free_count = np.zeros(walked.shape, np.int32)
    point_count = np.zeros(walked.shape, np.int32)
    if sparse is not None:
        carve_rays(free_count, sparse, grid, field=field)
        P = sparse["pts"]
        if field is not None and len(P):                            # heights above the floor of the cell each point is in
            jx, jz, inside = fl.to_cells(P[:, [0, 2]], grid)
            P = P[inside].copy()
            P[:, 1] -= field[jz[inside], jx[inside]]
            P = P[(P[:, 1] > STEP_BAND) | ~fl.steep(field, args.res)[jz[inside], jx[inside]]]
        pb = P[(P[:, 1] > args.band_min) & (P[:, 1] < args.band_max)]
        ix = np.floor((pb[:, 0] - grid["x0"]) / args.res).astype(int); iz = np.floor((pb[:, 2] - grid["z0"]) / args.res).astype(int)
        ok = (ix >= 0) & (ix < grid["w"]) & (iz >= 0) & (iz < grid["h"])
        np.add.at(point_count, (iz[ok], ix[ok]), 1)
    near_surface = cv2.dilate((point_count >= 2).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    strong_free = (free_count >= args.free_rays) & ~near_surface       # many rays crossed it and no structure point is there

    # obstacle score: how many slices of the walking band are covered (a flat wall is covered in every slice, a floater
    # in one or two), minus the cells the rays prove empty
    def occupancy(tau):
        return ((cov > tau).sum(0) >= args.min_slices) & ~strong_free
    # coverage level that counts as "solid" inside one slice
    surface_cells = point_count >= 2
    calibration = {"method": "fixed"}
    if args.tau is not None:
        tau = args.tau
    elif surface_cells.sum() >= 200 and strong_free.sum() >= 200:
        tau, calibration = choose_threshold(cov, args.min_slices, surface_cells, strong_free)
        calibration["method"] = "youden"
    elif core.any():                                              # no usable model evidence: keep the thin walked path unblocked
        for tau in TAUS:
            if float(occupancy(tau)[core > 0].mean()) <= args.target_fp:
                break
        calibration["method"] = "walked-path"
    else:
        tau = 0.3                                                 # nothing to calibrate on: a fixed default
    occ = occupancy(tau)
    fp = float(occ[core > 0].mean()) if core.any() else 0.0
    print(f"occupancy slice threshold {tau} ({calibration['method']}, min {args.min_slices} slices): {100 * fp:.2f}% of the walked path cells flagged")
    occ = occ | ((cv2.dilate((point_count >= args.point_cells).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & (walked == 0))
    free_seen = (free_count > 0).astype(np.uint8)
    floor_seen = (floor_cov > 0.02) if floor_cov is not None else np.zeros_like(walked, bool)
    observed = (free_seen > 0) | floor_seen | (walked > 0)
    # morphological closing of observed space: single-cell gaps between observed cells are free
    observed = cv2.morphologyEx(observed.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0

    state = np.full(walked.shape, UNKNOWN, np.uint8)
    state[observed] = FREE
    state[occ & (walked == 0)] = OCCUPIED
    state[walked > 0] = FREE                                         # a person stood here
    # thin the occupied set slightly so one-cell noise does not close a doorway
    occ_u8 = (state == OCCUPIED).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(occ_u8, connectivity=8)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < args.min_obstacle_cells:
            state[lab == i] = FREE if observed[lab == i].any() else UNKNOWN

    # agent clearance: a cell is navigable if every non-free cell is at least `radius` away
    nonfree = (state != FREE).astype(np.uint8)
    edges = fl.drop_edges(field, args.max_step) & (core == 0) if field is not None else None
    if edges is not None:
        nonfree[edges] = 1                                           # too tall to step over: the walked steps are the way up
    dist = cv2.distanceTransform(1 - nonfree, cv2.DIST_L2, 5) * args.res   # metres to the nearest non-free cell
    nav = (nonfree == 0) & (dist >= args.radius)
    # dead-end nicks narrower than a person only catch whoever walks past them
    k = int(0.35 / args.res) | 1
    nav = cv2.morphologyEx(nav.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    # a person really walked along the camera path, so it stays walkable even where a tight doorway or a noisy wall
    # would have eroded it away; this keeps rooms joined through the doors the camera went through
    nav |= (core > 0) & (state == FREE)
    # keep the connected region that holds most of the walked path
    n, lab = cv2.connectedComponents(nav.astype(np.uint8), connectivity=8)
    if n > 1:
        counts = np.array([(walked[lab == i] > 0).sum() for i in range(n)]); counts[0] = -1
        main = int(np.argmax(counts)) if counts.max() > 0 else int(np.argmax(np.bincount(lab.ravel())[1:]) + 1)
        nav_main = lab == main
    else:
        nav_main = nav
    walked_cells = core > 0
    zones = propose_zones(nav_main, grid)
    stats = {
        "cells": [grid["w"], grid["h"]],
        "res_m": args.res,
        "extent_m": [round(grid["w"] * args.res, 2), round(grid["h"] * args.res, 2)],
        "slice_threshold": tau,
        "threshold_calibration": calibration,
        "slices": int(len(heights)),
        "free_pct": round(100 * float((state == FREE).mean()), 2),
        "occupied_pct": round(100 * float((state == OCCUPIED).mean()), 2),
        "unknown_pct": round(100 * float((state == UNKNOWN).mean()), 2),
        "navigable_m2": round(float(nav_main.sum()) * args.res ** 2, 2),
        "components": int(n - 1),
        "walked_cells_flagged_occupied_pct": round(100 * float((state[walked_cells] == OCCUPIED).mean()) if walked_cells.any() else 0, 3),
        "walked_cells_navigable_pct": round(100 * float(nav_main[walked_cells].mean()) if walked_cells.any() else 0, 2),
        "floor_observed_pct_of_navigable": round(100 * float((floor_seen & nav_main).sum() / max(nav_main.sum(), 1)), 2),
        "proposed_zones": len(zones),
    }
    if level_info is not None:
        on_map = field[nav_main] if nav_main.any() else np.zeros(1)
        stats["levels"] = {**level_info, "floor_min_m": round(float(on_map.min()), 2), "floor_max_m": round(float(on_map.max()), 2),
                           "max_step_m": args.max_step, "edge_cells": int(edges.sum())}
    layers = {"state": state, "nav": nav_main, "dist": dist, "walked": walked, "occ": occ, "zones": zones, "floor": field}
    return grid, layers, stats


def save_json(path: Path, grid: dict, layers: dict, stats: dict, args, cams) -> None:
    state, nav = layers["state"], layers["nav"]
    out = {
        "version": VERSION,
        "frame": "metres, y up, floor at y=0; cell (ix,iz) covers x in [x0+ix*res, x0+(ix+1)*res), z likewise",
        "res": grid["res"], "origin": [grid["x0"], grid["z0"]], "size": [grid["w"], grid["h"]],
        "agentRadius": args.radius,
        "states": {"unknown": UNKNOWN, "free": FREE, "occupied": OCCUPIED},
        "cells": rle_encode(state),
        "navigable": rle_encode(nav.astype(np.uint8)),
        "stats": stats,
        "walked": [[round(float(c[0]), 3), round(float(c[2]), 3)] for c in (cams[:: max(1, len(cams) // 400)] if cams is not None else [])],
    }
    if layers.get("floor") is not None:                               # centimetres, same order as the cells
        out["floorCm"] = rle_encode(np.round(layers["floor"] * 100).astype(int))
        out["frame"] = out["frame"].replace("floor at y=0", "lowest floor at y=0, floorCm gives each cell's height")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, separators=(",", ":")))
    print("wrote", path, f"{path.stat().st_size / 1024:.1f} KB")


def save_png(path: Path, grid: dict, layers: dict, cams) -> None:
    state, nav = layers["state"], layers["nav"]
    img = np.zeros(state.shape + (3,), np.uint8)
    img[state == UNKNOWN] = (30, 26, 22)
    img[state == FREE] = (88, 76, 60)
    img[nav] = (122, 188, 123)
    img[state == OCCUPIED] = (60, 70, 230)
    scale = max(1, 900 // max(state.shape))
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    if cams is not None:
        for c in cams:
            p = (int((c[0] - grid["x0"]) / grid["res"] * scale), int((c[2] - grid["z0"]) / grid["res"] * scale))
            cv2.circle(img, p, 2, (61, 122, 255), -1)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)
    print("wrote", path)


def make_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Build the walkable navigation grid from a cleaned Gaussian splat.")
    ap.add_argument("ply", type=Path); ap.add_argument("config", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--sparse", type=Path, default=None, help="COLMAP sparse model dir (adds the camera path and visibility carving)")
    ap.add_argument("--res", type=float, default=0.05)
    ap.add_argument("--radius", type=float, default=0.25, help="agent radius in metres")
    ap.add_argument("--band-min", type=float, default=0.12); ap.add_argument("--band-max", type=float, default=1.6)
    ap.add_argument("--slice-step", type=float, default=0.10)
    ap.add_argument("--min-slices", type=int, default=3, help="slices of the band that must be covered for a cell to count as occupied")
    ap.add_argument("--point-cells", type=int, default=3, help="sparse points per cell that mark it occupied")
    ap.add_argument("--free-rays", type=int, default=8, help="camera rays through a cell that prove it empty, overriding the splat")
    ap.add_argument("--min-obstacle-cells", type=int, default=3)
    ap.add_argument("--target-fp", type=float, default=0.01, help="share of walked cells allowed to look blocked when calibrating")
    ap.add_argument("--tau", type=float, default=None, help="fixed per-slice coverage threshold (skips calibration)")
    ap.add_argument("--floor-evidence", action="store_true", default=True)
    ap.add_argument("--levels", action="store_true", help="the floor has steps or different heights (see floor_levels.py); needs --sparse")
    ap.add_argument("--max-step", type=float, default=0.28, help="with --levels: the tallest rise between neighbouring cells a visitor can step over, metres")
    ap.add_argument("--report", type=Path, default=None); ap.add_argument("--png", type=Path, default=None)
    return ap


def main() -> None:
    args = make_parser().parse_args()

    cfg = json.loads(args.config.read_text())
    splat = load_splat(args.ply, cfg)
    sparse = load_sparse(args.sparse, cfg) if args.sparse else None
    grid, layers, stats = build(splat, sparse, args)
    print(json.dumps(stats, indent=1))
    cams = sparse["cams"] if sparse else None
    save_json(args.out, grid, layers, stats, args, cams)
    zpath = args.out.with_name("zones.auto.json")
    zpath.write_text(json.dumps({"version": 1, "note": "proposed rooms; rename them in the tagging UI", "zones": layers["zones"]}, indent=1))
    print("wrote", zpath, f"({len(layers['zones'])} zones)")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True); args.report.write_text(json.dumps(stats, indent=2))
    if args.png:
        save_png(args.png, grid, layers, cams)


if __name__ == "__main__":
    sys.exit(main())
