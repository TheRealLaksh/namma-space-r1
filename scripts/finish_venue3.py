"""Adds seat rows, room names and the guided tour to the places of the finals venue.

Usage: python scripts/finish_venue3.py <pois.json> <final.ply> <config.json> [nav.json]

Rows, rooms and tour stops are written relative to the two hall doors (p: metres from Door A towards Door B, q: metres
from the back wall towards the stage), so they follow the model when it is rebuilt. Seat rows are not assumed: the ridges
of the seat backs are measured in the model between the aisles, and the file is refused when they do not look like rows.
"""
import json
import sys
from pathlib import Path

import numpy as np
from plyfile import PlyData

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from build_navgrid import frame_transform, rle_decode, rle_encode  # noqa: E402

ORDINAL = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth")
ROOM_WORDS = {"hall": ["auditorium", "theatre", "seminar hall"], "stage-area": ["backstage"], "steps-a": ["stairs to hall"], "steps-b": ["stairs to hall"],
              "lobby": ["foyer", "waiting area"], "toilets": ["washrooms", "restrooms"], "corridor": ["hallway", "passage"]}
ROWS = 9            # counted in the video: one against the back wall, eight more towards the stage
ROOMS = [           # id, name, colour, p from, p to, q from, q to
    ("hall", "Hall", "#e0a458", -1.3, 7.9, 0.1, 8.8),
    ("stage-area", "Stage area", "#c98bdb", -1.6, 7.9, 8.8, 15.2),
    ("steps-a", "Steps to Door A", "#7abc7b", -1.0, 1.4, -4.3, 0.1),
    ("steps-b", "Steps to Door B", "#7abc7b", 5.3, 7.9, -4.3, 0.1),
    ("lobby", "Lobby", "#6ea8fe", -3.0, 8.4, -13.4, -4.3),
    ("toilets", "Toilets passage", "#5cc4c0", -10.6, -3.0, -11.6, -8.0),
    ("corridor", "Long corridor", "#f08c7c", -3.8, -1.35, -4.3, 13.8),
]
TOUR = [
    ("lifts", "You step out of the lift on the third floor. Everything you see was rebuilt from phone video, with no 3D modelling by hand.", 8),
    ("accessible-toilet", "Signs stay readable, so the places people ask for most can be found by name.", 7),
    ("counter", "The lobby counter. White walls and glass are the hardest surfaces for this method.", 7),
    ("door-b", "Up the steps and into the hall. The map knows the height of every floor, so routes can climb.", 7),
    ("right-aisle", "The stepped aisle. The seats are marked as obstacles, so the route keeps to the steps.", 7),
    ("stage", "On the stage, looking back at the whole hall. The route found the steps up by itself.", 11),
    ("door-a", "Back up the other aisle to Door A. Two doors look the same, but the map tells them apart.", 7),
    ("fire-stairs", "And the way out: the fire stairs, beside the lifts where we began.", 8),
]


def row_ridges(depth: np.ndarray, height: np.ndarray, count: int) -> np.ndarray:
    """Depth of each seat row: the evenly spaced comb of `count - 1` ridges that best fits the tops, plus the wall row."""
    grid = np.arange(0.6, 8.6, 0.05)
    top = np.array([np.percentile(height[(depth >= g) & (depth < g + 0.1)], 90) if ((depth >= g) & (depth < g + 0.1)).sum() > 25 else np.nan for g in grid])
    trend = np.poly1d(np.polyfit(grid[np.isfinite(top)], top[np.isfinite(top)], 1))
    ridge = np.where(np.isfinite(top), np.clip(top - trend(grid), -0.3, 0.3), -0.1)
    best = max(((np.interp(first + pitch * np.arange(count - 1), grid, ridge).mean(), first, pitch)
                for pitch in np.arange(0.84, 1.0, 0.01) for first in np.arange(0.7, 1.3, 0.05) if first + pitch * (count - 2) < 8.0))
    if best[0] < 0.03:
        raise SystemExit(f"no clear seat rows found (score {best[0]:.3f}): check the hall before naming rows")
    print(f"seat rows: pitch {best[2]:.2f} m, score {best[0]:.2f}")
    return np.r_[0.3, best[1] + best[2] * np.arange(count - 1)]


def even_gaps(nav_file: Path, rows: np.ndarray, a: np.ndarray, across: np.ndarray, forward: np.ndarray, width: float) -> None:
    """Gives every gap between two seat rows the same walkway, and marks the seats between them as solid.

    Only two of the eight gaps were filmed from inside, so the map knew only those two as floor. The team confirmed on site
    that all rows are full and equally spaced. The walkway of the walked gaps is measured (its place and width relative to
    the seat back in front of it) and repeated at every measured row; its floor joins the two aisles at that depth.
    """
    nav = json.loads(nav_file.read_text())
    if nav["stats"].get("seat_gaps"):
        raise SystemExit("the seat gaps of this map are already done: rebuild nav.json first")
    w, h = nav["size"]
    walk, cells = rle_decode(nav["navigable"], (h, w)), rle_decode(nav["cells"], (h, w))
    floor = rle_decode(nav["floorCm"], (h, w), np.int16)
    z, x = np.mgrid[:h, :w]
    flat = np.stack([nav["origin"][0] + (x + 0.5) * nav["res"], nav["origin"][1] + (z + 0.5) * nav["res"]], axis=-1) - a
    p, q = flat @ across / width, flat @ forward
    middle = (p > 0.15) & (p < 0.85)
    steps = np.arange(-0.65, 0.2, 0.05)
    open_share = np.array([[walk[middle & (np.abs(q - r - s) < 0.03)].mean() for s in steps] for r in rows[1:]])
    walked = np.flatnonzero(open_share.max(1) > 0.97)
    if not len(walked):
        raise SystemExit("no seat gap was walked from aisle to aisle: cannot measure a walkway")
    lanes = [(steps[open_share[k] > 0.8].min(), steps[open_share[k] > 0.8].max()) for k in walked]
    near, far = np.median(lanes, axis=0)
    pitch = float(np.median(np.diff(rows[1:])))
    block = (p > 0.09) & (p < 0.93) & (q > rows[0] - 0.3) & (q < rows[-1] + pitch + near)
    over = block & (walk == 1)                                           # a phone held over the seats is not a way through them
    for r in rows[1:]:
        over &= ~((q > r + near - 0.025) & (q < r + far + 0.025))
    seats = block & ((walk == 0) | over)
    cells[seats], walk[seats] = 2, 0
    for k, r in enumerate(rows[1:]):
        lane = (p > 0.0) & (p < 1.0) & (q > r + near - 0.025) & (q < r + far + 0.025)
        depth = np.abs(q - r - (near + far) / 2) < 0.15
        ends = [float(np.median(floor[depth & (walk == 1) & (np.abs(p - side) < 0.04)])) for side in (0.0, 1.0)]
        new = lane & (walk == 0)
        floor[new] = np.round(ends[0] + (ends[1] - ends[0]) * p[new]).astype(np.int16)
        walk[lane], cells[lane] = 1, 1
        print(f"  gap {len(rows) - 1 - k}: depth {r + near:.2f} to {r + far:.2f} m, floor {ends[0]:.0f} / {ends[1]:.0f} cm{' (walked)' if k in walked else ''}")
    nav["navigable"], nav["cells"], nav["floorCm"] = rle_encode(walk), rle_encode(cells), rle_encode(floor)
    nav["stats"]["navigable_m2"] = round(float(walk.sum()) * nav["res"] ** 2, 1)
    nav["stats"]["seat_gaps"] = {"gaps": len(rows) - 1, "walked": len(walked), "lane_m": round(float(far - near + 0.05), 2),
                                 "basis": "rows measured in the model; equal spacing and full rows confirmed on site by the team"}
    nav_file.write_text(json.dumps(nav))


def main() -> None:
    file, ply, config = map(Path, sys.argv[1:4])
    doc = json.loads(file.read_text(encoding="utf-8"))
    place = {p["id"]: np.array(p["position"]) for p in doc["pois"]}
    a, b = place["door-a"][[0, 2]], place["door-b"][[0, 2]]
    width = float(np.linalg.norm(b - a))
    across = (b - a) / width
    forward = np.array([-across[1], across[0]])
    forward *= np.sign((place["stage"][[0, 2]] - a) @ forward)
    at = lambda p, q: (a + p * across + q * forward).round(3).tolist()
    stretch = width / 6.45                                               # the rooms were measured when the doors were 6.45 m apart

    cfg = json.loads(config.read_text())
    s, F, off = frame_transform(cfg)
    v = PlyData.read(ply)["vertex"].data
    solid = v["opacity"] > 0.4
    xyz = s * np.c_[v["x"], v["y"], v["z"]][solid] @ F.T + off
    flat = xyz[:, [0, 2]] - a
    p, q = flat @ across / width, flat @ forward
    seats = (p > 0.25) & (p < 0.75) & (q > 0) & (q < 9)
    rows = row_ridges(q[seats], xyz[seats, 1], ROWS)

    if len(sys.argv) > 4:
        even_gaps(Path(sys.argv[4]), rows, a, across, forward, width)

    doc["pois"] = [x for x in doc["pois"] if not x["id"].startswith("row-")]
    for k, depth in enumerate(rows[::-1], start=1):
        near = (np.abs(q - depth) < 0.15) & (p > 0.2) & (p < 0.8)
        x, z = at(0.3 * width, depth)
        stand = at(0.0, min(depth + 1.5, rows[-1] + 1.1))                # in the left aisle, a little in front of the row: that is where it was filmed
        where = "front row, nearest the stage" if k == 1 else "back row, against the wall" if k == ROWS else f"{k - 1} rows behind the front"
        doc["pois"].append({"id": f"row-{k}", "name": f"Row {k}", "category": "seating", "aliases": [f"seat row {k}", f"{ORDINAL[k - 1]} row", "seating"] + (["front row"] if k == 1 else ["last row", "back row"] if k == ROWS else []),
                            "description": f"Seat row {k} of {ROWS}, {where}.", "position": [x, round(float(np.percentile(xyz[near, 1], 80)), 3), z],
                            "standAt": stand, "seenFrom": stand})
    hall = at(0.5 * width, rows[3])                                        # from the stage, look back at the seats
    for x in doc["pois"]:
        if x["id"] == "stage":
            x["view"] = [hall[0], round(float(place["control-room"][1]) - 0.6, 3), hall[1]]
    doc["zones"] = [{"id": i, "name": n, "color": c, "aliases": ROOM_WORDS.get(i, []), "polygon": [at(x * stretch, y * stretch) for x, y in ((p0, q0), (p1, q0), (p1, q1), (p0, q1))]} for i, n, c, p0, p1, q0, q1 in ROOMS]
    known = {x["id"] for x in doc["pois"]}
    doc["tour"] = [{"id": i, "caption": c, "hold": h, **({"look": more[0]} if more else {})} for i, c, h, *more in TOUR if i in known]
    file.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"{len(doc['pois'])} places, {len(doc['zones'])} rooms, {len(doc['tour'])} tour stops; doors {width:.2f} m apart")


if __name__ == "__main__":
    main()
