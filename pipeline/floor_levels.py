"""Floor heights for venues that are not flat: stepped aisles, a raised stage, a landing with steps down to a lobby.

Used with `--levels` by build_navgrid.py, remove_floaters.py and view_settings.py. Without that flag every step keeps
its single floor at y = 0.

The phone is the witness: it was carried at a steady height, so the floor under each filming position is the camera's
height minus the carrying height. The carrying height is measured, not assumed: it is the drop below the cameras at which
the model has the most surface. Each floor height is then moved onto the model's own surface when there is one close by.
Every other map cell takes the height of a nearby stretch of the path, preferring a height at which the model really
has a surface in that cell (so the edge of a stage falls where the stage ends, not halfway to it).

One height per map cell: two floors on top of each other need one map each.
"""
from __future__ import annotations

import cv2
import numpy as np

BIN = 0.05            # metres between two floor heights that are told apart
PATH_GAP = 1.0        # metres between two filming positions that are not joined (a new clip, or frames that were lost)
NEAR = 0.25           # metres around a filming position that count as "under the camera"


def split_runs(cams: np.ndarray, max_gap: float = PATH_GAP) -> list[np.ndarray]:
    """Index ranges of the filming positions (in filming order) that follow each other without a jump."""
    if len(cams) == 0:
        return []
    jump = np.flatnonzero(np.linalg.norm(np.diff(cams, axis=0), axis=1) > max_gap) + 1
    return np.split(np.arange(len(cams)), jump)


def smooth_heights(cams: np.ndarray, window: int = 9) -> np.ndarray:
    """Camera heights with the bob of walking removed: a running median inside each unbroken run."""
    out = cams[:, 1].astype(float).copy()
    half = window // 2
    for run in split_runs(cams):
        y = cams[run, 1]
        for k, i in enumerate(run):
            reach = min(half, k, len(run) - 1 - k)            # symmetric, so a steady climb is not pulled to one side
            out[i] = np.median(y[k - reach:k + reach + 1])
    return out


def drops_below(cams: np.ndarray, heights: np.ndarray, points: np.ndarray, radius: float = NEAR) -> list[np.ndarray]:
    """For every filming position, how far below it each nearby surface point lies (metres)."""
    if not len(points):
        return [np.zeros(0)] * len(cams)
    origin = np.minimum(points[:, [0, 2]].min(0), cams[:, [0, 2]].min(0)) - radius
    cell = np.floor((points[:, [0, 2]] - origin) / radius).astype(np.int64)        # buckets as wide as the radius
    width = int(max(cell[:, 1].max(), np.floor((cams[:, 2].max() - origin[1]) / radius))) + 3
    key = cell[:, 0] * width + cell[:, 1]
    order = np.argsort(key, kind="stable")
    key, P = key[order], points[order]
    out = []
    for c, h in zip(cams, heights):
        i, j = np.floor((c[[0, 2]] - origin) / radius).astype(np.int64)
        near = []
        for di in (-1, 0, 1):                                      # three neighbouring buckets in z are one slice of `key`
            lo, hi = np.searchsorted(key, [(i + di) * width + j - 1, (i + di) * width + j + 2])
            near.append(P[lo:hi])
        near = np.concatenate(near)
        near = near[np.hypot(near[:, 0] - c[0], near[:, 2] - c[2]) <= radius]
        out.append(h - near[:, 1])
    return out


def carrying_height(drops: list[np.ndarray], lo: float = 0.9, hi: float = 1.9, step: float = 0.02) -> float | None:
    """The drop below the cameras where most of them have a surface. Every position has one vote to spread over its
    points, so a few spots above dense clutter cannot decide it. None when too few positions saw anything below."""
    edges = np.arange(lo, hi + step / 2, step)
    votes, voters = np.zeros(len(edges) - 1), 0
    for d in drops:
        h = np.histogram(d, edges)[0].astype(float)
        if h.sum() >= 3:
            votes += h / h.sum()
            voters += 1
    if voters < 10:
        return None
    smooth = np.convolve(votes, np.ones(5) / 5, mode="same")
    k = int(np.argmax(smooth))
    return float((edges[k] + edges[k + 1]) / 2)


def surface_votes(drops: list[np.ndarray], heights: np.ndarray, levels: np.ndarray, enough: int = 8) -> np.ndarray:
    """votes[i, k] in 0..1: how clearly the model has a surface at levels[k] under filming position i."""
    out = np.zeros((len(drops), len(levels)))
    step = levels[1] - levels[0]
    for i, d in enumerate(drops):
        y = heights[i] - d
        y = y[d > 0.6]                                         # anything nearer to the phone is not floor
        h = np.histogram(y, np.r_[levels - step / 2, levels[-1] + step / 2])[0].astype(float)
        out[i] = np.minimum((h + 0.5 * (np.r_[h[1:], 0] + np.r_[0, h[:-1]])) / enough, 1.0)
    return out


def steady_floor(wanted: np.ndarray, votes: np.ndarray, levels: np.ndarray, joined: np.ndarray, hold: float, trust: float,
                 below_lowest: float = 0.0) -> np.ndarray:
    """The floor along the walk that explains the camera best: level index per filming position.

    Cost of a floor: how far the phone is from its usual height above it, minus `trust` metres where the model shows a
    surface at that height, plus `hold` times every metre the floor goes up or down. Lowering the phone to film something
    is therefore read as the arm moving, while climbing steps (the phone never comes back down) is read as the floor
    rising. y = 0 is the lowest wide floor make_config.py found, so each metre under it costs `below_lowest` more.
    Solved exactly by dynamic programming; a steady climb costs the same however long it takes."""
    n, k = len(wanted), len(levels)
    step = levels[1] - levels[0]
    unary = np.abs(wanted[:, None] - levels[None]) - trust * votes + below_lowest * np.maximum(-levels, 0)
    cost, back = unary[0].copy(), np.zeros((n, k), int)
    for i in range(1, n):
        pay = (hold if joined[i] else hold / 4) * step         # after a jump (new clip) the floor may really be another one
        best, source = cost.copy(), np.arange(k)
        for j in range(1, k):
            if best[j - 1] + pay < best[j]:
                best[j], source[j] = best[j - 1] + pay, source[j - 1]
        for j in range(k - 2, -1, -1):
            if best[j + 1] + pay < best[j]:
                best[j], source[j] = best[j + 1] + pay, source[j + 1]
        back[i] = source
        cost = best + unary[i]
    out = np.zeros(n, int)
    out[-1] = int(np.argmin(cost))
    for i in range(n - 1, 0, -1):
        out[i - 1] = back[i, out[i]]
    return out


def path_floor(cams: np.ndarray, points: np.ndarray, fallback_height: float = 1.4, hold: float = 18.0, trust: float = 0.25,
               snap: float = 0.08, below_lowest: float = 0.5) -> tuple[np.ndarray, dict]:
    """(floor height under every filming position, what was measured). `hold` is half the number of filming positions a
    change must last before it counts as the floor and not the arm."""
    heights = smooth_heights(cams)
    drops = drops_below(cams, heights, points)
    carried = carrying_height(drops)
    measured = carried is not None
    carried = carried if measured else fallback_height
    wanted = heights - carried
    levels = np.arange(np.floor(wanted.min() / BIN) - 1, np.ceil(wanted.max() / BIN) + 2) * BIN
    joined = np.ones(len(cams), bool)
    for run in split_runs(cams):
        joined[run[0]] = False
    floor = levels[steady_floor(wanted, surface_votes(drops, heights, levels), levels, joined, hold, trust, below_lowest)]
    snapped = 0
    for i, d in enumerate(drops):                              # settle on the model's surface when there is one close by
        near = heights[i] - d
        near = near[np.abs(near - floor[i]) <= snap]
        if len(near) >= 5:
            floor[i] = float(np.median(near))
            snapped += 1
    for run in split_runs(cams):                               # one bad spot must not make a hole or a bump
        f = floor[run]
        floor[run] = [np.median(f[max(0, k - 2):k + 3]) for k in range(len(f))] if len(f) >= 3 else f
    return floor, {"phone_height_m": round(carried, 3), "phone_height_measured": measured,
                   "positions_on_surface_pct": round(100 * snapped / max(len(cams), 1), 1)}


def dense_path(cams: np.ndarray, floor: np.ndarray, step: float, max_gap: float = PATH_GAP) -> np.ndarray:
    """The walked path as closely spaced (x, floor height, z) samples; jumps are not bridged."""
    P = np.c_[cams[:, 0], floor, cams[:, 2]]
    out = [P[:1]]
    for a, b, ca, cb in zip(P[:-1], P[1:], cams[:-1], cams[1:]):
        if np.linalg.norm(cb - ca) > max_gap:
            out.append(b[None])
            continue
        n = max(1, int(np.ceil(np.hypot(b[0] - a[0], b[2] - a[2]) / step)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.concatenate(out)


def to_cells(xz: np.ndarray, grid: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(ix, iz, inside) of world points on the map."""
    ix = np.floor((xz[:, 0] - grid["x0"]) / grid["res"]).astype(int)
    iz = np.floor((xz[:, 1] - grid["z0"]) / grid["res"]).astype(int)
    return ix, iz, (ix >= 0) & (ix < grid["w"]) & (iz >= 0) & (iz < grid["h"])


def floor_field(path: np.ndarray, grid: dict, surface=None, worth: float = 1.0, solid: float = 0.3) -> np.ndarray:
    """Floor height of every map cell.

    path     dense (x, floor, z) samples of the walk
    surface  function (height) -> coverage per cell at that height, or None
    worth    metres of extra distance that a fully covered surface at the candidate height makes up for"""
    ix, iz, ok = to_cells(path[:, [0, 2]], grid)
    level = np.round(path[:, 1] / BIN).astype(int)
    shape = (grid["h"], grid["w"])
    best = np.full(shape, np.inf, np.float32)
    field = np.zeros(shape, np.float32)
    for b in np.unique(level[ok]):
        away = np.ones(shape, np.uint8)
        sel = ok & (level == b)
        away[iz[sel], ix[sel]] = 0
        score = cv2.distanceTransform(away, cv2.DIST_L2, 5) * grid["res"]
        if surface is not None:
            score = score - worth * np.minimum(surface(b * BIN) / solid, 1.0)
        better = score < best
        best[better] = score[better]
        field[better] = b * BIN
    walked_sum, walked_n = np.zeros(shape), np.zeros(shape)    # on the path itself the measured height is the answer
    np.add.at(walked_sum, (iz[ok], ix[ok]), path[ok, 1])
    np.add.at(walked_n, (iz[ok], ix[ok]), 1)
    on = walked_n > 0
    field[on] = (walked_sum[on] / walked_n[on]).astype(np.float32)
    return cv2.medianBlur(field, 5)


def fill_pits(field: np.ndarray, res: float, across: float = 1.5, deep: float = 0.15, largest: float = 4.0) -> tuple[np.ndarray, int]:
    """The floor without false holes: (floor, number filled).

    A shiny floor mirrors the ceiling, and the mirror image reads as a surface far below it. Such a hole is small and closed
    in by higher floor on all sides, which no real floor of a building is: steps and a stage edge are open on one side."""
    field, filled = field.copy(), 0
    for size in (across, across / 2):
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(size / res / 2) + 1,) * 2)
        low = ((cv2.morphologyEx(field, cv2.MORPH_CLOSE, k) - field) > deep).astype(np.uint8)
        n, label, stats, _ = cv2.connectedComponentsWithStats(low, connectivity=8)
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            if area * res * res > largest:
                continue
            cut = np.s_[max(0, y - 4):y + h + 4, max(0, x - 4):x + w + 4]
            pit = (label[cut] == i).astype(np.uint8)
            ring = (cv2.dilate(pit, np.ones((7, 7), np.uint8)) > 0) & (pit == 0)
            around = field[cut][ring]
            if len(around) and np.percentile(around, 15) - np.median(field[cut][pit > 0]) > deep * 0.6:
                field[cut][pit > 0] = np.median(around)
                filled += 1
    return field, filled


def steep(field: np.ndarray, res: float, within: float = 0.35, rise: float = 0.14) -> np.ndarray:
    """Cells on or right beside steps, where the next tread is above this one's floor."""
    k = np.ones((2 * int(round(within / res)) + 1,) * 2, np.uint8)
    return (cv2.dilate(field, k) - cv2.erode(field, k)) > rise


def drop_edges(field: np.ndarray, max_step: float) -> np.ndarray:
    """Cells beside a rise or fall too tall to step over (the edge of a stage)."""
    k = np.ones((3, 3), np.uint8)
    return (cv2.dilate(field, k) - cv2.erode(field, k)) > max_step
