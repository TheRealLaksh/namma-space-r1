"""Step 5: place the model for the viewer using the real camera path.

Usage: python pipeline/make_config.py <colmap_model_dir> <cleaned.ply> viewer/assets/config.json [--phone-height 1.4]

COLMAP's world frame is arbitrary: it is whatever the first camera looked along, so if the phone started tilted down
the whole model is tilted. This script finds the real vertical and the floor from the data, so any capture lines up:

  * up: the average direction the phone's top edge pointed. People hold a phone upright and turn through many headings,
    so the sideways and forward parts cancel and what is left is the real up (it works even when the lens is tilted
    down on purpose),
  * walls: large near-vertical planes of structure points refine "up" (walls are vertical), removing the few degrees a
    consistently tilted lens leaves behind; without usable walls a plane fitted to the floor does the same,
  * floor: the lowest layer under the camera path that covers a wide area (tabletops are higher layers),
  * scale: the phone height above that floor, assumed to be --phone-height metres unless a measured factor is applied
    afterwards with rescale_config.py,
  * heading: the first camera ends up at the origin facing -z,
  * walking bounds: the filmed path plus a margin.

The result is a rotation (Euler angles in three.js XYZ order, so the viewer reads it as is), a scale and an offset:
viewer_point = Rot * (scale * colmap_point) + offset.
"""
import argparse
import json
from pathlib import Path

import numpy as np


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v)


def estimate_up(cam_up: np.ndarray) -> np.ndarray:
    """World up from the image-up direction of every camera (they average out to the vertical)."""
    return unit(cam_up.mean(axis=0))


def horizontal_basis(up: np.ndarray) -> np.ndarray:
    """Two unit vectors (rows) spanning the plane at right angles to `up`."""
    helper = np.array([1.0, 0.0, 0.0]) if abs(up[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
    a = unit(np.cross(up, helper))
    return np.stack([a, np.cross(up, a)])


def estimate_floor(pts: np.ndarray, cams: np.ndarray, up: np.ndarray, margin: float = 0.15) -> tuple[float, float]:
    """Return (floor_level, camera_level) as heights along `up`, in model units.

    Structure points under the filmed path (plus `margin` of its extent) are binned by height, and each layer is scored by
    the floor area it covers rather than by how many points it holds: a wall of printed paper has thousands of points but
    covers only a thin line, while even a plain tiled floor covers the room. The floor is the lowest layer covering a real
    share of the widest layer (a bed or table top covers area too, but higher up)."""
    h_pts, h_cam = pts @ up, cams @ up
    cam_level = float(np.median(h_cam))
    flat = horizontal_basis(up)
    path, spread = cams @ flat.T, pts @ flat.T
    extent = max(float(np.ptp(path, axis=0).max()), 1e-9)
    ok = np.all((spread > path.min(0) - margin * extent) & (spread < path.max(0) + margin * extent), axis=1) & (h_pts < cam_level)
    below, spread = h_pts[ok], spread[ok]
    if len(below) < 50:
        raise SystemExit("too few structure points below the camera path to find a floor; check that the lens saw the floor (SOP: tilt down)")
    span = cam_level - np.percentile(below, 1)
    edges = np.linspace(cam_level - span * 1.05, cam_level, 61)
    layer = np.digitize(below, edges) - 1
    inside = (layer >= 0) & (layer < 60)
    cells = np.floor(spread[inside] / (extent / 80)).astype(np.int64)
    occupied = np.unique(np.c_[layer[inside], cells], axis=0)
    cover = np.bincount(occupied[:, 0], minlength=60).astype(float)
    smooth = np.convolve(cover, np.ones(3) / 3, mode="same")
    peak = np.flatnonzero(smooth >= 0.3 * smooth.max())[0]   # the lowest layer with a real share of area is the floor
    while peak + 1 < len(smooth) and smooth[peak + 1] > smooth[peak]:
        peak += 1                                            # climb to that layer's widest bin (smoothing starts it one bin low)
    centre, width = (edges[peak] + edges[peak + 1]) / 2, edges[1] - edges[0]
    floor = float(np.median(below[np.abs(below - centre) <= 1.5 * width]))
    return floor, cam_level


def level_walls(pts: np.ndarray, cams: np.ndarray, up: np.ndarray, planes: int = 10, trials: int = 700,
                max_tilt_deg: float = 20.0, max_correction_deg: float = 12.0) -> tuple[np.ndarray, float | None]:
    """Refine `up` from the walls; returns (up, correction in degrees) or (up, None) when the walls cannot tell.

    Walls are vertical, so up is the direction at right angles to all their normals. Large near-vertical planes are pulled
    out one by one (RANSAC with nearby seed points); the solution needs walls in at least two clearly different
    directions that agree with each other. Walls are usually far better textured than floors, so this is preferred."""
    rng = np.random.default_rng(11)
    extent = max(float(np.ptp(cams @ horizontal_basis(up).T, axis=0).max()), 1e-9)
    rest = pts if len(pts) <= 60000 else pts[rng.choice(len(pts), 60000, replace=False)]
    tol, reach, limit = 0.008 * extent, 0.45 * extent, np.sin(np.radians(max_tilt_deg))
    walls = []
    for _ in range(planes):
        if len(rest) < 200:
            break
        sample = rest if len(rest) <= 15000 else rest[rng.choice(len(rest), 15000, replace=False)]
        best = None
        for _ in range(trials):
            seed = sample[rng.integers(len(sample))]
            near = sample[np.linalg.norm(sample - seed, axis=1) < 0.15 * extent]
            if len(near) < 20:
                continue
            a, b, c = near[rng.choice(len(near), 3, replace=False)]
            n = np.cross(b - a, c - a)
            length = np.linalg.norm(n)
            if length < 1e-12 or abs(n @ up) > limit * length:
                continue
            n = n / length
            support = int(((np.abs((sample - a) @ n) < tol) & (np.linalg.norm(sample - a, axis=1) < reach)).sum())
            if best is None or support > best[0]:
                best = (support, a, n)
        if best is None:
            break
        _, centre, n = best
        for _ in range(3):                                     # least squares on the supporting points
            on = (np.abs((rest - centre) @ n) < tol) & (np.linalg.norm(rest - centre, axis=1) < reach)
            if on.sum() < 10:
                break
            centre = rest[on].mean(0)
            n = np.linalg.svd(rest[on] - centre, full_matrices=False)[2][-1]
        on = (np.abs((rest - centre) @ n) < tol) & (np.linalg.norm(rest - centre, axis=1) < reach)
        if on.sum() < 0.01 * len(pts[:60000]):
            break
        if abs(n @ up) <= limit:
            walls.append((n, float(on.sum())))
        rest = rest[~on]
    if len(walls) < 2:
        return up, None
    normals, weights = np.array([w[0] for w in walls]), np.array([w[1] for w in walls])
    keep, solved = np.ones(len(walls), bool), up
    for _ in range(5):
        values, vectors = np.linalg.eigh((normals[keep] * weights[keep, None]).T @ normals[keep])
        solved = vectors[:, 0] if vectors[:, 0] @ up > 0 else -vectors[:, 0]
        off = np.degrees(np.arcsin(np.clip(np.abs(normals @ solved), 0, 1)))
        keep = off < max(2.5, 2 * float(np.median(off)))
        if keep.sum() < 2:
            return up, None
    angle = float(np.degrees(np.arccos(np.clip(solved @ up, -1, 1))))
    if values[1] < 20 * max(values[0], 1e-12) or angle > max_correction_deg:      # one wall direction only, or implausible
        return up, None
    return unit(solved), angle


def floor_frame(pts: np.ndarray, cams: np.ndarray, cam_ups: np.ndarray, phone_height: float = 1.4,
                max_wall_correction: float = 12.0) -> dict:
    """The vertical and the floor of a reconstruction: {up, floor, cam_level, walls_deg, floor_deg}.

    Up starts as the average image-up direction, is refined from the walls when they can tell, otherwise from the floor
    plane itself. Heights are measured along up, in model units."""
    up = estimate_up(cam_ups)
    up, walls_deg = level_walls(pts, cams, up, max_correction_deg=max_wall_correction)
    floor, cam_level = estimate_floor(pts, cams, up)
    floor_deg = 0.0
    if walls_deg is None:
        up, floor_deg = level_floor(pts, cams, up, floor, cam_level, phone_height)
        if floor_deg:
            floor, cam_level = estimate_floor(pts, cams, up)
    return {"up": up, "floor": floor, "cam_level": cam_level, "walls_deg": walls_deg, "floor_deg": floor_deg}


def level_floor(pts: np.ndarray, cams: np.ndarray, up: np.ndarray, floor: float, cam_level: float,
                phone_height: float = 1.4, band: float = 0.15, tol: float = 0.03, max_tilt_deg: float = 12.0,
                trials: int = 600, near: float = 1.5) -> tuple[np.ndarray, float]:
    """Refine `up` with a plane fitted to the floor points; returns (up, correction in degrees).

    The average image-up direction is only exact when the headings of a walk cancel out. A lens held tilted down along a
    one-way walk leaves a few degrees of error, which tilts the whole floor and corrupts the height slices used for
    navigation. The floor itself is a far better witness: RANSAC over the structure points close to the first floor
    estimate, accepted only when many points agree and the plane is close to the first estimate."""
    unit_m = phone_height / max(cam_level - floor, 1e-9)      # metres per model unit
    xy = np.eye(3) - np.outer(up, up)
    path_xy, pts_xy = cams @ xy.T, pts @ xy.T
    lo, hi = path_xy.min(0) - near / unit_m, path_xy.max(0) + near / unit_m
    under = np.all((pts_xy > lo) & (pts_xy < hi), axis=1)
    cand = pts[under & (np.abs(pts @ up - floor) < band / unit_m)]
    if len(cand) < 200:
        return up, 0.0
    rng = np.random.default_rng(7)
    if len(cand) > 20000:
        cand = cand[rng.choice(len(cand), 20000, replace=False)]
    limit, cos_min = tol / unit_m, np.cos(np.radians(max_tilt_deg))
    best = None
    for _ in range(trials):
        a, b, c = cand[rng.choice(len(cand), 3, replace=False)]
        n = np.cross(b - a, c - a)
        length = np.linalg.norm(n)
        if length < 1e-12:
            continue
        n = n / length
        if np.dot(n, up) < 0:
            n = -n
        if np.dot(n, up) < cos_min:
            continue
        inliers = np.abs((cand - a) @ n) < limit
        if best is None or inliers.sum() > best.sum():
            best = inliers
    if best is None or best.sum() < max(200, 0.3 * len(cand)):
        return up, 0.0
    for _ in range(2):                                         # least squares on the inliers, then re-select them
        centre = cand[best].mean(0)
        n = np.linalg.svd(cand[best] - centre, full_matrices=False)[2][-1]
        if np.dot(n, up) < 0:
            n = -n
        best = np.abs((cand - centre) @ n) < limit
    if np.dot(n, up) < cos_min:
        return up, 0.0
    return unit(n), float(np.degrees(np.arccos(np.clip(np.dot(n, up), -1, 1))))


def rotation_to_euler_xyz(R: np.ndarray) -> np.ndarray:
    """Rotation matrix to degrees (x, y, z) for three.js's default 'XYZ' Euler order (matrix = Rx Ry Rz)."""
    y = np.arcsin(np.clip(R[0, 2], -1, 1))
    if abs(R[0, 2]) < 0.9999999:
        x, z = np.arctan2(-R[1, 2], R[2, 2]), np.arctan2(-R[0, 1], R[0, 0])
    else:
        x, z = np.arctan2(R[2, 1], R[1, 1]), 0.0
    return np.degrees([x, y, z])


def euler_xyz_to_rotation(deg) -> np.ndarray:
    a, b, c = np.radians(deg)
    Rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    Ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    Rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return Rx @ Ry @ Rz


def build_config(cams: np.ndarray, cam_up: np.ndarray, cam_fwd: np.ndarray, pts: np.ndarray,
                 phone_height: float = 1.4, margin: float = 0.8, speed: float = 1.3, turn: float = 0.0,
                 max_wall_correction: float = 12.0) -> dict:
    # drop cameras that drifted far outside the reconstructed structure
    up0 = estimate_up(cam_up)
    xy0 = np.eye(3) - np.outer(up0, up0)
    plo, phi = np.percentile(pts @ xy0.T, 0.5, axis=0), np.percentile(pts @ xy0.T, 99.5, axis=0)   # a side corridor holds few points
    slack = 0.25 * (phi - plo)
    keep = np.all((cams @ xy0.T > plo - slack) & (cams @ xy0.T < phi + slack), axis=1)
    cams, cam_up, cam_fwd = cams[keep], cam_up[keep], cam_fwd[keep]
    frame = floor_frame(pts, cams, cam_up, phone_height, max_wall_correction)
    up, floor, cam_level = frame["up"], frame["floor"], frame["cam_level"]
    height_units = cam_level - floor
    if height_units <= 0:
        raise SystemExit("floor estimate is above the cameras; calibrate by hand with the C panel")
    s = phone_height / height_units                          # model units -> metres

    # rotation: up -> +y, the first camera's heading -> -z
    f0 = cam_fwd[0] - np.dot(cam_fwd[0], up) * up
    if np.linalg.norm(f0) < 1e-6:                            # first camera looked straight down: use the average heading
        f0 = (cam_fwd - (cam_fwd @ up)[:, None] * up).mean(0)
    z_axis = -unit(f0)
    y_axis = up
    x_axis = unit(np.cross(y_axis, z_axis))
    R = np.stack([x_axis, y_axis, z_axis])                   # rows are the viewer axes in model coordinates
    if turn:                                                 # turn the whole venue, so that a chosen side is up on the map
        t = np.radians(turn)
        R = np.array([[np.cos(t), 0, np.sin(t)], [0, 1, 0], [-np.sin(t), 0, np.cos(t)]]) @ R
    c0 = cams[0]
    off = -s * R @ c0
    off[1] = -s * floor                                      # a point's height is s * (up . p) + off_y, so the floor lands at y = 0
    cam_v = s * cams @ R.T + off
    bounds = [float(cam_v[:, 0].min() - margin), float(cam_v[:, 0].max() + margin), float(cam_v[:, 2].min() - margin), float(cam_v[:, 2].max() + margin)]
    f_view = R @ cam_fwd[0]
    yaw = float(np.degrees(np.arctan2(-f_view[0], -f_view[2])))
    return {
        "rotation": [float(v) for v in rotation_to_euler_xyz(R)],
        "scale": float(s),
        "offset": [float(v) for v in off],
        "eyeY": phone_height,
        "start": [float(cam_v[0, 0]), float(cam_v[0, 2])],
        "startYaw": yaw,
        "speed": speed,
        "bounds": bounds,
        "cameras": int(len(cams)),
        "assumedPhoneHeightM": phone_height,
        "tiltCorrectedDeg": float(np.degrees(np.arccos(np.clip(np.dot(up, np.array([0.0, -1.0, 0.0])), -1, 1)))),
        "wallsLevelledDeg": None if frame["walls_deg"] is None else round(frame["walls_deg"], 2),
        "floorLevelledDeg": round(frame["floor_deg"], 2),
    }


def model_arrays(rec) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(camera centres, image-up directions, structure points, viewing directions) in filming order."""
    ims = sorted(rec.images.values(), key=lambda i: i.name)
    centres = np.array([i.projection_center() for i in ims])
    ups = np.array([i.cam_from_world().rotation.matrix().T @ np.array([0.0, -1.0, 0.0]) for i in ims])   # camera y is down
    forwards = np.array([i.viewing_direction() for i in ims])
    points = np.array([p.xyz for p in rec.points3D.values()])
    return centres, ups, points, forwards


def main() -> None:
    import pycolmap

    ap = argparse.ArgumentParser()
    ap.add_argument("model", type=Path)
    ap.add_argument("ply", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--phone-height", type=float, default=1.4, help="assumed camera height above floor, metres")
    ap.add_argument("--margin", type=float, default=0.8, help="metres beyond the filmed path")
    ap.add_argument("--turn", type=float, default=0.0, help="degrees to turn the venue on the map (0: the first camera looks up the map)")
    ap.add_argument("--speed", type=float, default=1.3, help="walking speed, m/s")
    ap.add_argument("--max-wall-correction", type=float, default=12.0,
                    help="degrees the walls may move the vertical away from the average phone direction (a long walk with many headings needs little)")
    args = ap.parse_args()

    rec = pycolmap.Reconstruction(str(args.model))
    centres, ups, points, forwards = model_arrays(rec)
    cfg = build_config(centres, ups, forwards, points, args.phone_height, args.margin, args.speed, args.turn, args.max_wall_correction)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cfg, indent=2))
    print(json.dumps({k: (v if not isinstance(v, float) else round(v, 3)) for k, v in cfg.items()}))
    print(f"model tilt corrected: {cfg['tiltCorrectedDeg']:.1f} degrees from COLMAP's frame; scale {cfg['scale']:.3f} m/unit")


if __name__ == "__main__":
    main()
