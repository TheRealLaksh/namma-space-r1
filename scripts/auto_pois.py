"""Step 2 of automatic places: signs and objects found in single frames become places in 3D.

Usage: python scripts/auto_pois.py <solved_sparse> <config.json> <out.json> --signs a.jsonl ... --objects b.jsonl ...

Reads what scripts/auto_pois_scan.py found. A box gets its depth from the solved points that this very frame observed inside it. The
same thing seen from several frames is merged in 3D; it is kept only with at least `--views` frames, filmed from
places at least `--baseline` metres apart. Names and categories come from the sign text or the kind of object.
Hand-marked places are not read here at all; scripts/auto_pois_compare.py does the comparison afterwards.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from build_navgrid import frame_transform  # noqa: E402

# kind: name, category, search words, how far apart (m) two sightings can be and still be the same thing
KINDS = {
    "gents": ("Gents toilet", "amenity", "men washroom restroom toilet", 1.2),
    "ladies": ("Ladies toilet", "amenity", "women washroom restroom toilet", 1.2),
    "toilet": ("Toilet", "amenity", "washroom restroom bathroom", 1.2),
    "extinguisher": ("Fire extinguisher", "safety", "fire safety cylinder", 0.9),
    "hose": ("Fire hose cabinet", "safety", "hose reel fire box", 1.2),
    "plan": ("Evacuation plan", "safety", "map emergency floor plan", 1.0),
    "staircase": ("Staircase door", "safety", "stairs emergency exit push bar", 1.5),
    "exit": ("Fire exit sign", "safety", "emergency exit way out", 1.0),
    "shaft": ("Service shaft", "equipment", "electrical power cupboard", 1.2),
    "bin": ("Waste bins", "amenity", "dustbin trash garbage recycle", 1.2),
    "office": ("Office", "area", "room", 1.5),
    "lift": ("Lift", "access", "elevator lifts", 1.2),
    "door": ("Door", "access", "entrance", 0.9),
    "counter": ("Counter", "furniture", "reception desk information", 2.2),
    "stage": ("Stage", "area", "platform podium", 4.0),
    "screen": ("Screen", "equipment", "display projector", 2.5),
    "seats": ("Seats", "seating", "chairs rows", 4.0),
    "steps": ("Steps", "access", "stairs", 2.0),
    "railing": ("Railing", "area", "window side", 3.0),
}
SIGNS = [  # kind, words that must all be read (small reading errors allowed) close together in one frame
    ("gents", ["GENTS"]), ("ladies", ["LADIES"]), ("toilet", ["TOILETS"]), ("toilet", ["TOILET"]), ("plan", ["EVACUATION", "PLAN"]), ("plan", ["EVACUATIONPLAN"]), ("plan", ["EMERGENCYEVACUATIONPLAN"]),
    ("hose", ["HOSE", "REEL"]), ("hose", ["HOSE", "CABINET"]), ("hose", ["HOSE", "BOX"]), ("extinguisher", ["EXTINGUISHER"]), ("extinguisher", ["POWDER"]),
    ("extinguisher", ["SAFEX"]), ("staircase", ["STAIRCASE"]), ("staircase", ["PUSHBARTOOPEN"]), ("exit", ["FIRE", "EXIT"]), ("shaft", ["SHAFT"]),
    ("shaft", ["LVSHAFT"]), ("bin", ["WETWASTE"]), ("bin", ["DRYWASTE"]), ("office", ["OFFICE"]),
]
OBJECT_LEAST = 0.30                                                      # one value for every kind, fixed before the comparison
SIGN_LEAST = 0.70
SKIP = {"window", "toilet"}                                              # asked for, but not a place by itself


def words_of(found: list) -> list[tuple[str, float, list]]:
    """Single words with their box (a line of text is cut evenly), and whole lines without spaces."""
    out = []
    for text, score, box in found:
        if score < SIGN_LEAST:
            continue
        parts = re.findall(r"[A-Z]+", text.upper().replace(".", ""))
        for w in {*parts, "".join(parts)}:
            if len(w) >= 3:
                out.append((w, score, box))
    return out


def same(word: str, want: str) -> bool:
    return word == want if len(want) <= 4 else difflib.SequenceMatcher(None, word, want).ratio() >= 0.8


def read_signs(found: list) -> list[tuple[str, float, list, str]]:
    words, hits = words_of(found), []
    for kind, need in SIGNS:
        for first, score, box in words:
            if not same(first, need[0]):
                continue
            group, scores, text = [box], [score], [first]
            tall = box[3] - box[1]
            for more in need[1:]:
                near = [(w, s, b) for w, s, b in words if same(w, more) and abs((b[0] + b[2]) - (box[0] + box[2])) / 2 < 5 * tall and abs((b[1] + b[3]) - (box[1] + box[3])) / 2 < 5 * tall]
                if not near:
                    break
                w, s, b = min(near, key=lambda n: abs(n[2][1] - box[1]) + abs(n[2][0] - box[0]))
                group.append(b), scores.append(s), text.append(w)
            else:
                g = np.array(group)
                hits.append((kind, min(scores), [int(g[:, 0].min()), int(g[:, 1].min()), int(g[:, 2].max()), int(g[:, 3].max())], " ".join(text)))
    return hits


def main() -> None:
    import pycolmap

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("config", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--signs", type=Path, nargs="+", default=[])
    ap.add_argument("--objects", type=Path, nargs="+", default=[])
    ap.add_argument("--views", type=int, default=3)
    ap.add_argument("--baseline", type=float, default=0.4)
    ap.add_argument("--weak", action="store_true", help="also list what was seen too rarely to count")
    args = ap.parse_args()
    sightings = defaultdict(list)                                        # frame -> (kind, score, box, source, text)
    scanned = {"sign": set(), "object": set()}
    for path in args.signs:
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            scanned["sign"].add(row["frame"])
            sightings[row["frame"]] += [(k, s, b, "sign", t) for k, s, b, t in read_signs(row["found"])]
    for path in args.objects:
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            scanned["object"].add(row["frame"])
            sightings[row["frame"]] += [(k, s, b, "object", k) for k, s, b in row["found"] if s >= OBJECT_LEAST and k not in SKIP]

    rec = pycolmap.Reconstruction(str(args.sparse))
    s, F, off = frame_transform(json.loads(args.config.read_text()))
    cloud = np.array([p.xyz for p in rec.points3D.values()])
    spots, lost = defaultdict(list), 0
    for image in rec.images.values():
        if not sightings.get(image.name):
            continue
        seen = [(p.xy, p.point3D_id) for p in image.points2D if p.has_point3D()]
        xy, pose, cam = np.array([a for a, _ in seen]).reshape(-1, 2), image.cam_from_world(), rec.cameras[image.camera_id]
        everyone = None
        z = np.array([(pose * rec.points3D[i].xyz)[2] for _, i in seen])
        eye = s * F @ image.projection_center() + off
        for kind, score, box, source, text in sightings[image.name]:
            mid, half = np.array([box[0] + box[2], box[1] + box[3]]) / 2, np.array([box[2] - box[0], box[3] - box[1]]) / 2
            if not (0 < mid[0] < cam.width and 0 < mid[1] < cam.height):
                continue
            inside = (np.abs(xy - mid) <= np.maximum(0.8 * half, 22)).all(1)
            if inside.sum() < 4:
                inside = (np.abs(xy - mid) <= np.maximum(1.5 * half, 45)).all(1)
            if inside.sum() >= 4:
                depth = float(np.percentile(z[inside], 40))
            else:                                                        # a frame placed late has no points of its own: use everyone's
                if everyone is None:
                    local = cloud @ pose.rotation.matrix().T + pose.translation
                    local = local[(local[:, 2] > 0.15) & (local[:, 2] < 9 / s)]
                    everyone = np.asarray(cam.img_from_cam(local)), local[:, 2]
                inside = (np.abs(everyone[0] - mid) <= np.maximum(half, 25)).all(1)
                if inside.sum() < 4:
                    lost += 1
                    continue
                depth = float(np.percentile(everyone[1][inside], 25))    # the front surface, not the wall behind
            ray = cam.cam_from_img(mid)
            spot = s * F @ (pose.inverse() * (np.array([ray[0], ray[1], 1.0]) * depth)) + off
            if s * depth > 9:                                            # too far away to place well
                continue
            spots[kind].append((spot, score, image.name, source, text, eye, mid, s * depth))
    places, weak = [], []
    for kind, items in spots.items():
        name, category, aliases, reach = KINDS[kind]
        items.sort(key=lambda i: i[7] / i[1])                            # near and sure sightings first: they set the centres
        groups: list = []
        for item in items:
            near = [(np.linalg.norm((np.median([g[0] for g in group], 0) - item[0]) * [1, 0.5, 1]), group) for group in groups]   # a sign hangs above its thing
            distance, group = min(near, key=lambda n: n[0], default=(np.inf, None))
            if distance <= reach * (1 + 0.08 * item[7]):
                group.append(item)
            else:
                groups.append([item])
        for group in groups:
            best = {}
            for g in group:                                              # a frame counts once
                if g[2] not in best or g[1] > best[g[2]][1]:
                    best[g[2]] = g
            group = list(best.values())
            eyes = np.array([g[5] for g in group])
            spread = float(np.linalg.norm(eyes - eyes[0], axis=1).max())
            if len(group) < args.views or spread < args.baseline:
                weak.append(f"{kind}: {len(group)} views, cameras {spread:.2f} m apart, {np.round(np.median([g[0] for g in group], 0), 2).tolist()} {group[0][2]}")
                continue
            near = sorted(group, key=lambda g: g[7])[: max(3, len(group) // 2)]
            place = np.median([g[0] for g in near], 0)
            top = np.mean(sorted((g[1] for g in group), reverse=True)[:5])
            texts = defaultdict(int)
            for g in group:
                if g[3] == "sign":
                    texts[g[4]] += 1
            shown = sorted(group, key=lambda g: g[7] / g[1])
            places.append({"kind": kind, "name": name, "category": category, "aliases": aliases.split(), "position": [round(float(v), 3) for v in place],
                           "confidence": round(float(top * (1 - np.exp(-len(group) / 4))), 2), "views": len(group), "cameras_apart_m": round(spread, 1),
                           "spread_m": round(float(np.median(np.linalg.norm([g[0] - place for g in group], axis=1))), 2),
                           "found_by": sorted({g[3] for g in group}), "sign_text": max(texts, key=texts.get) if texts else None,
                           "frames": [{"frame": g[2], "pixel": [round(float(v)) for v in g[6]], "score": g[1], "by": g[3]} for g in shown[:6]]})
    places.sort(key=lambda p: (p["kind"], -p["confidence"]))
    count = defaultdict(int)
    for p in places:
        count[p["kind"]] += 1
        p["id"] = f"auto-{p['kind']}-{count[p['kind']]}"
        if sum(q["kind"] == p["kind"] for q in places) > 1:
            p["name"] += f" {count[p['kind']]}"
    args.out.write_text(json.dumps({"method": "sign reading (RapidOCR) and open-vocabulary detection (OWLv2) on our own frames, placed with solved points and merged across frames; no hand marks used",
                                    "frames_read_for_signs": len(scanned["sign"]), "frames_searched_for_objects": len(scanned["object"]), "least_views": args.views, "least_camera_distance_m": args.baseline,
                                    "object_score_at_least": OBJECT_LEAST, "sign_score_at_least": SIGN_LEAST, "places": places}, indent=1), encoding="utf-8")
    for p in places:
        print(f"{p['id']:20s} conf {p['confidence']:.2f} views {p['views']:3d} spread {p['spread_m']:.2f} {p['position']} {p['sign_text'] or ''} {'+'.join(p['found_by'])}")
    if args.weak:
        print("not enough views:", *weak, sep="\n  ")
    print(f"{len(places)} places; {lost} sightings had no solved points to place them")


if __name__ == "__main__":
    main()
