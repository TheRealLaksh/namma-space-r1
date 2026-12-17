"""Step 3 of automatic places: honest comparison with the hand-marked ones, and a picture sheet to check every detection by eye.

Usage: python scripts/auto_pois_compare.py <auto.json> <hand pois.json> <images_dir> <report.json> [--sheet sheet.jpg]

A hand-marked place counts as found when a detection of the right kind lies within 1.5 m of it on the floor plan (4 m for the stage
and other large things, where the mark is one spot on a big object). Rows and aisles are left out: rows are measured from the
model, an aisle is free space and not an object. Nothing is copied from the hand marks into the detections.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

RIGHT = {  # hand id -> kinds that mean the same thing
    "stage": ["stage"], "stage-screen": ["screen"], "stage-steps": ["steps"], "door-a": ["door"], "door-b": ["door"], "front-exit": ["door", "exit"],
    "backstage-door": ["door"], "counter": ["counter"], "lifts": ["lift"], "evacuation-plan": ["plan"], "evacuation-plan-corridor": ["plan"], "gents": ["gents"],
    "ladies": ["ladies"], "accessible-toilet": ["toilet"], "fire-stairs": ["staircase"], "fire-stairs-corridor": ["staircase"], "hose-cabinet": ["hose"],
    "hose-cabinet-corridor": ["hose"], "bins": ["bin"], "glass-side": ["railing"], "electrical-shaft": ["shaft"], "control-room": ["window"],
}
WIDE = {"stage": 4, "stage-screen": 4, "counter": 2.5, "glass-side": 4, "lifts": 2.5}

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for name in ("auto", "hand", "images", "report"):
    ap.add_argument(name, type=Path)
ap.add_argument("--sheet", type=Path)
args = ap.parse_args()
auto = json.loads(args.auto.read_text(encoding="utf-8"))["places"]
hand = [p for p in json.loads(args.hand.read_text(encoding="utf-8"))["pois"] if not p["id"].startswith("row-") and p["id"] not in ("left-aisle", "right-aisle")]
flat = lambda a, b: float(np.hypot(a[0] - b[0], a[2] - b[2]))
pairs = sorted((flat(h["position"], a["position"]), h["id"], a["id"]) for h in hand for a in auto
               if a["kind"] in RIGHT.get(h["id"], ["extinguisher"] if h["id"].startswith("extinguisher") else []))
found, used = {}, set()
for d, h, a in pairs:
    if h not in found and a not in used and d <= WIDE.get(h, 1.5):
        found[h] = (a, d)
        used.add(a)
by = {p["id"]: p for p in hand}
rows = [{"hand": h["id"], "found_as": found.get(h["id"], (None,))[0], "distance_on_plan_m": round(found[h["id"]][1], 2) if h["id"] in found else None} for h in hand]
extra = [a["id"] for a in auto if a["id"] not in used]
small = [r["distance_on_plan_m"] for r in rows if r["found_as"] and r["hand"] not in WIDE]
report = {"hand_marked_compared": len(hand), "found": len(found), "missed": [r["hand"] for r in rows if not r["found_as"]],
          "detections": len(auto), "not_in_the_hand_list": extra, "median_distance_m_small_things": round(float(np.median(small)), 2) if small else None,
          "largest_distance_m_small_things": max(small, default=None), "rows": rows}
args.report.write_text(json.dumps(report, indent=1), encoding="utf-8")
for r in rows:
    print(f"{r['hand']:26s} {r['found_as'] or 'MISSED':22s} {r['distance_on_plan_m'] if r['found_as'] else ''}")
print({k: v for k, v in report.items() if k != "rows"})
if args.sheet:
    tiles = []
    for a in auto:
        f = a["frames"][0]
        picture = cv2.imread(str(args.images / f["frame"]))
        x, y = f["pixel"]
        cv2.circle(picture, (x, y), 40, (0, 255, 255), 6)
        x, y = int(np.clip(x, 400, 1200)), int(np.clip(y, 225, 675))
        tile = cv2.resize(picture[y - 225:y + 225, x - 400:x + 400], (400, 225))
        cv2.putText(tile, f"{a['id'][5:]} {a['views']}v {'' if a['id'] in used else 'NEW?'}", (6, 24), 0, 0.75, (0, 0, 255) if a["id"] not in used else (0, 255, 0), 2)
        tiles.append(tile)
    while len(tiles) % 6:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(args.sheet), np.vstack([np.hstack(tiles[k:k + 6]) for k in range(0, len(tiles), 6)]))
