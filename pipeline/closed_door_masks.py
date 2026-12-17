"""Training masks that keep each hall door SHUT and solid: the opposite of leaf_masks.py.

Usage: python pipeline/closed_door_masks.py <doors.json> <leaves.json> <solved_sparse> <frame_times.json> <dataset> <out>
                                            [--people <dir>] [--old <masks dir>] [--margin 1.5] [--show <dir>]
                                            [--tape-changing R02:103.5:110.2] [--only R02:100:112]

Until build 4 the shut leaf was ignored in training and the doorway was filled with the lobby, so the closed doors came
out see-through (a ghost of the lobby over a half-transparent leaf). Now the shut views train normally and only the
frames in which a leaf stood open or was moving lose the space it swings through (the whole quarter cylinder about the
hinge, 0 to 135 degrees, as door_set.py draws it; from the hall side only the part seen through the doorway). The tape
band across Door A is ignored in hall-side views taken after it was pulled off, so the model keeps the taped door that
the hall footage shows (and while it was being peeled off, --tape-changing). People and carried-away things are masked as before (leaf_masks.py).

Open windows: the union of `open` and `keep` in doors.json and `open` in leaves.json for the same door, widened by
--margin seconds on both sides (a door closer is still moving for a moment after the marked end).
Writes into <out> (255 train, 0 ignore, same size and names as <dataset>/masks) only the masks that differ from --old
(missing file = all 255), all-white ones included where a door mask is taken away, plus override.json: frame -> reason.
Nothing in <dataset> is changed; merge by copying <out>/*.png over the dataset's masks folder.
--only redoes just the frames in that clip window and keeps the rest of <out> (override.json is merged).
--respect <masks dir>: frames whose mask there is all black (switched off, e.g. too blurry) get no override, so a merge
never switches them back on; they are listed under "left_switched_off".
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from door_masks import clip_near  # noqa: E402
from door_set import draw, load_doors  # noqa: E402


def windows(door: dict, leaf: dict | None, margin: float) -> list[tuple[str, float, float]]:
    spans = [*door.get("open", []), *door.get("keep", []), *((leaf or {}).get("open", []))]
    return [(c, a - margin, b + margin) for c, a, b in spans]


def within(clip: str, t: float, spans) -> bool:
    return any(clip.startswith(c) and a <= t <= b for c, a, b in spans)


def swing_space(door, mask, cam, pose, landing: bool, sector: tuple = (0, 135)) -> np.ndarray:
    """1 where the leaf could be anywhere between `sector` degrees open (door_set.py's wedges; default shut to 135)."""
    y0, y1 = -0.02, 1.02
    gone = np.zeros_like(mask)
    for a in range(int(sector[0]), int(sector[1]), 6):
        tips = [(1.06 * np.cos(np.radians(b)), 1.06 * np.sin(np.radians(b))) for b in (a, a + 6.5)]
        (xa, za), (xb, zb) = tips
        for x, z in tips:
            gone |= draw(mask, cam, pose, door.world([[0, y0, 0], [x, y0, z], [x, y1, z], [0, y1, 0]]))
        gone |= draw(mask, cam, pose, door.world([[xa, y0, za], [xb, y0, zb], [xb, y1, zb], [xa, y1, za]]))
    if landing:
        return gone
    opening = draw(mask, cam, pose, door.world([[-0.04, y0, 0], [1.02, y0, 0], [1.02, y1, 0], [-0.04, y1, 0]]))
    return gone & opening


def main() -> None:
    import pycolmap

    from leaf_masks import leaf_corners, triangulate

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("doors", "leaves", "sparse", "times", "dataset", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--people", type=Path)
    ap.add_argument("--old", type=Path, help="masks the dataset trained with so far (default <dataset>/masks)")
    ap.add_argument("--margin", type=float, default=1.5)
    ap.add_argument("--least-points", type=int, default=3)
    ap.add_argument("--show", type=Path, help="write small pictures of every changed frame with the new mask in red")
    ap.add_argument("--tape-changing", default="R02:103.5:110.2", help="clip:from:to while the tape was being peeled off (comma list)")
    ap.add_argument("--only", help="clip:from:to: redo only these frames, keep the rest of <out>")
    ap.add_argument("--keep-angle", action="store_true", help="while a leaf stood propped open (`keep` in doors.json) mask only "
                    "the leaf at that angle, not the whole swing, so the view through the open doorway trains")
    ap.add_argument("--respect", type=Path, help="masks of the dataset being trained: all-black ones stay as they are")
    args = ap.parse_args()
    span = lambda text: [(c, float(a), float(b)) for c, a, b in (x.split(":") for x in text.split(",") if x)]
    changing, only = span(args.tape_changing), span(args.only) if args.only else None
    old_dir = args.old or args.dataset / "masks"
    doors, times = load_doors(args.doors), json.loads(args.times.read_text())
    spec = json.loads(args.leaves.read_text())
    leaves = {leaf["name"].replace(" leaf", ""): leaf for leaf in spec["leaves"]}
    solved = pycolmap.Reconstruction(str(args.sparse))
    flat = pycolmap.Reconstruction(str(args.dataset / "sparse/0"))

    # leaf_masks.py's rule for the old shut-leaf masks, to say exactly which frames lose one
    ids = np.array(list(solved.points3D.keys()))
    pts = np.array([solved.points3D[i].xyz for i in ids])
    old_rule = {}
    for name, leaf in leaves.items():
        quad = leaf_corners(solved, leaf)
        reach = 0.25 * np.linalg.norm(quad[0] - quad[3])
        normal = np.cross(quad[1] - quad[0], quad[3] - quad[0])
        normal /= np.linalg.norm(normal)
        near = (np.abs((pts - quad[0]) @ normal) < 0.15 * reach) & (np.linalg.norm(pts - quad.mean(0), axis=1) < 3 * reach)
        seen: dict = {}
        for k in ids[near]:
            for e in solved.points3D[k].track.elements:
                seen[e.image_id] = seen.get(e.image_id, 0) + 1
        old_rule[name] = (leaf, quad, {solved.images[i].name for i, n in seen.items() if n >= args.least_points})
    things = []
    for thing in spec.get("things", []):
        centre, _, _ = triangulate(solved, [(v["frame"], v["pixel"]) for v in thing["views"]])
        things.append((thing, centre))

    previous = json.loads((args.out / "override.json").read_text()) if only and (args.out / "override.json").exists() else None
    if not only:
        shutil.rmtree(args.out, ignore_errors=True)
        if args.show:
            shutil.rmtree(args.show, ignore_errors=True)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.show:
        args.show.mkdir(parents=True, exist_ok=True)
    report: dict = {k: v for k, v in previous["frames"].items() if not within(v["clip"], v["t"], only)} if previous else {}
    counts = {"frames": 0, "changed": 0, "door_mask_removed": 0, "swing_masked": 0, "tape_masked": 0, "same_as_old_rule": 0, "old_files": 0}
    for image in sorted(flat.images.values(), key=lambda i: i.name):
        clip, t = times[image.name]
        if only and not within(clip, t, only):
            continue
        counts["frames"] += 1
        cam, pose = flat.cameras[image.camera_id], image.cam_from_world()
        (args.out / f"{Path(image.name).stem}.png").unlink(missing_ok=True)
        stem = Path(image.name).stem
        base = np.full((cam.height, cam.width), 255, np.uint8)
        person = args.people / f"{stem}.png" if args.people else None
        if person and person.exists():
            base = cv2.resize(cv2.imread(str(person), cv2.IMREAD_GRAYSCALE), (cam.width, cam.height), interpolation=cv2.INTER_NEAREST)
        for thing, centre in things:
            local = pose * centre
            if local[2] < thing["radius"] or not within(clip, t, thing["hide"]):
                continue
            u, v = cam.img_from_cam(local)
            size = cam.mean_focal_length() * thing["radius"] / local[2]
            if -size < u < cam.width + size and -size < v < cam.height + size:
                cv2.circle(base, (round(u), round(v)), round(size), 0, -1)

        old_file = old_dir / f"{stem}.png"
        old = cv2.imread(str(old_file), cv2.IMREAD_GRAYSCALE) if old_file.exists() else None
        counts["old_files"] += old is not None
        old = np.full_like(base, 255) if old is None else cv2.resize(old, (cam.width, cam.height), interpolation=cv2.INTER_NEAREST)

        replay, removed = base.copy(), []
        for name, (leaf, quad, watchers) in old_rule.items():
            if image.name not in watchers or within(clip, t, leaf["open"]):
                continue
            polygon = clip_near(np.array([pose * p for p in quad]), 0.02)
            if len(polygon) < 3:
                continue
            pixels = np.clip([cam.img_from_cam(p) for p in polygon], -4 * cam.width, 4 * cam.width)
            cv2.fillPoly(replay, [np.round(pixels).astype(np.int32)], 0)
            removed.append(name)
        counts["same_as_old_rule"] += bool((replay == old).all())

        new, why = base.copy(), []
        for door in doors:
            name = door.spec["name"]
            landing = door.local(image.projection_center())[2] > 0
            still = [(c, a + 0.5, b - 0.5) for c, a, b in door.spec.get("keep", [])]
            if args.keep_angle and within(clip, t, still):
                # propped open at a known angle: only the leaf itself, so the landing seen through the doorway trains
                gone = swing_space(door, new, cam, pose, landing, (door.spec["angle"] - 14, door.spec["angle"] + 14))
                if gone.any():
                    new[gone > 0] = 0
                    why.append(f"{name} propped open at {door.spec['angle']} deg at {t:.1f}s: only the leaf masked")
                    counts["swing_masked"] += 1
            elif within(clip, t, windows(door.spec, leaves.get(name), args.margin)):
                gone = swing_space(door, new, cam, pose, landing)
                if gone.any():
                    new[gone > 0] = 0
                    why.append(f"{name} open or moving at {t:.1f}s: swing space masked")
                    counts["swing_masked"] += 1
            else:
                tape = door.spec.get("tape", [])
                taped = any(within(clip, t, [[c, a, b]]) for c, a, b, _ in tape) and not within(clip, t, changing)
                if tape and not landing and not taped:
                    x0, x1, t0, t1 = tape[0][3]
                    band = draw(new, cam, pose, door.world([[x0, t0, 0], [x1, t0, 0], [x1, t1, 0], [x0, t1, 0]]))
                    if band.any():
                        new[band > 0] = 0
                        why.append(f"{name} shut, its tape coming or gone: tape band masked")
                        counts["tape_masked"] += 1
        lost = [n for n in removed if not any(n in w and "swing" in w for w in why)]
        if lost and ((old == 0) & (new == 255)).any():
            why.insert(0, f"{', '.join(lost)} shut: old shut-leaf mask removed, trains normally")
            counts["door_mask_removed"] += 1
        if (new != old).any():
            counts["changed"] += 1
            cv2.imwrite(str(args.out / f"{stem}.png"), new)
            report[image.name] = {"clip": clip, "t": round(t, 2), "reason": "; ".join(why) or "people or things mask differs",
                                  "all_white": bool((new == 255).all())}
            if args.show:
                picture = cv2.imread(str(args.dataset / "images" / image.name))
                if picture is not None:
                    red = new == 0
                    picture[red] = (0.4 * picture[red] + 0.6 * np.array([0, 0, 255])).astype(np.uint8)
                    cv2.putText(picture, f"{clip[:3]} {t:.1f}s {stem[6:]}", (20, 70), 0, 2.4, (0, 255, 255), 5)
                    cv2.imwrite(str(args.show / f"{clip[:3]}_{t:07.1f}_{stem}.jpg"), cv2.resize(picture, (640, 360)))
    left_off = sorted(set(previous.get("left_switched_off", [])) if previous else set())
    if args.respect:
        for name in list(report):
            m = cv2.imread(str(args.respect / f"{Path(name).stem}.png"), cv2.IMREAD_GRAYSCALE)
            if m is not None and not m.any():
                del report[name]
                (args.out / f"{Path(name).stem}.png").unlink(missing_ok=True)
                left_off.append(name)
        left_off = sorted(set(left_off))
    if previous:
        counts = {"last_pass": counts, "changed_total": len(report)}
    counts["left_switched_off"] = len(left_off)
    (args.out / "override.json").write_text(json.dumps({"note": __doc__.split("\n")[0], "margin_s": args.margin,
                                                         "counts": counts, "left_switched_off": left_off,
                                                         "frames": dict(sorted(report.items()))}, indent=1))
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
