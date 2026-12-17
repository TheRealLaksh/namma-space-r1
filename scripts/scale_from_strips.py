"""True scale from tape strips of known length, wherever they lie (floor, stage, door).

Usage: python scripts/scale_from_strips.py <strips.json> <sparse_dir> <images_dir> [--report out.json]

strips.json: {"metres": 1.0, "strips": [{"name", "views": [{"frame", "ends": [[u, v], [u, v]]}, ...]}]}
Rough ends are enough: the blue strip is found between them and its real ends are measured in the original frame. Each end
is triangulated from all its views. Every strip gives its own scale; how far the strips differ shows how much the model
is bent. (scale_from_floor.py needs marks on one flat floor; this does not.)
"""
from __future__ import annotations

import argparse
import json
import sys
from itertools import combinations, product
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from leaf_masks import triangulate  # noqa: E402


def strip_ends(picture: np.ndarray, rough: np.ndarray, room: int = 45) -> np.ndarray | None:
    """Ends of the blue strip near the two rough ends, in the same order."""
    h, w = picture.shape[:2]
    lane = np.zeros((h, w), np.uint8)
    along = (rough[1] - rough[0]) / np.linalg.norm(rough[1] - rough[0])
    cv2.line(lane, tuple(np.round(rough[0] - room * along).astype(int).tolist()), tuple(np.round(rough[1] + room * along).astype(int).tolist()), 255, room)
    hsv = cv2.cvtColor(picture, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, (98, 130, 60), (118, 255, 255)) & lane
    blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(blue)
    if count < 2:
        return None
    ys, xs = np.nonzero(labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    points = np.c_[xs, ys].astype(float)
    centre = points.mean(0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    axis *= np.sign(axis @ along)
    s = (points - centre) @ axis
    low, high = np.percentile(s, [0.2, 99.8])
    ends = np.array([points[np.abs(s - e) < 4].mean(0) for e in (low, high)])
    return ends if np.linalg.norm(ends - rough, axis=1).max() < 1.6 * room else None


def agree(rec, views: list, limit: float = 12.0):
    """(ends in 3D, number of views, worst error, angle) for the largest set of views that fit one strip.

    A strip filmed from its other side has its ends swapped, and a misplaced camera fits nothing, so every way round and
    every subset is tried, largest first."""
    views = [v for v in views if v[0] in {i.name for i in rec.images.values()}]
    for size in range(len(views), 1, -1):
        best = None
        for chosen in combinations(views, size):
            for flips in product((0, 1), repeat=size - 1):
                turned = [(f, e[::-1] if k else e) for (f, e), k in zip(chosen, (0, *flips))]
                found = [triangulate(rec, [(f, e[k]) for f, e in turned]) for k in (0, 1)]
                error = max(f[1] for f in found)
                if error < limit and (best is None or error < best[2]):
                    best = ([f[0] for f in found], size, error, min(f[2] for f in found))
        if best:
            return best
    return None


def main() -> None:
    import pycolmap

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("strips", type=Path)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("images", type=Path)
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    spec, rec = json.loads(args.strips.read_text()), pycolmap.Reconstruction(str(args.sparse))
    solved, rows = {i.name for i in rec.images.values()}, []
    for strip in spec["strips"]:
        views = []
        for view in strip["views"]:
            ends = strip_ends(cv2.imread(str(args.images / view["frame"])), np.array(view["ends"], float))
            print(f"{strip['name']} {view['frame']}: {'ends ' + str(np.round(ends).astype(int).tolist()) if ends is not None else 'strip not found'}"
                  f"{'' if view['frame'] in solved else ' (frame not solved)'}")
            if ends is not None:
                views.append((view["frame"], ends))
        found = agree(rec, views)
        if found is None or found[3] < 2:
            print(f"{strip['name']}: skipped, " + ("no two views agree" if found is None else "all views from almost the same spot"))
            continue
        (a, b), size, error, angle = found
        rows.append({"name": strip["name"], "metres_per_unit": round(spec["metres"] / float(np.linalg.norm(a - b)), 5),
                     "views": f"{size} of {len(views)}", "error_px": round(error, 1), "angle_deg": round(angle, 1)})
        print(rows[-1])
    if not rows:
        raise SystemExit("no strip could be measured")
    scales = np.array([r["metres_per_unit"] for r in rows])
    result = {"metres_per_unit": round(float(np.median(scales)), 5), "spread_pct": round(float(100 * (scales.max() - scales.min()) / np.median(scales)), 2),
              "basis": f"{len(rows)} tape strips of {spec['metres']} m, each triangulated from several frames", "strips": rows}
    print(json.dumps(result))
    if args.report:
        args.report.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
