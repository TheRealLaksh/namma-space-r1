"""Add frames to stretches that were solved in the wrong place, and match them only to where they can really be.

Usage: python pipeline/densify.py <clips_dir> <workdir> <hall_db> <spec.json> [--step extract|match|all]

spec.json: {"clip": "R01_Hall", "stretches": [[from, to], ...], "gap": 0.2, "seen_from": [["R02", from, to], ...]}
`stretches` are seconds whose matches point to a look-alike place. Their old matches to anything but neighbouring seconds
are deleted, extra frames are added every `gap` seconds, and the stretch is matched to its neighbours in time, to the other
stretches and to the frames of `seen_from`, which show the same real place.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
from pathlib import Path

import numpy as np

from join_spaces import PAIR
from select_frames import extract, pick, read_scan

COLMAP = Path(__file__).resolve().parent.parent / "tools/colmap/app/bin/colmap.exe"


def add_frames(clips: Path, work: Path, spec: dict, fps: float = 30.0) -> list[str]:
    """The sharpest frame of every `gap` seconds in the stretches, added to <work>/images and frame_times.json."""
    times_file = work / "frame_times.json"
    times = json.loads(times_file.read_text())
    video = next(p for p in clips.iterdir() if p.stem == spec["clip"])
    used = {round(t * fps) for name, t in times.values() if name == video.name}
    sharp, _ = read_scan(work / "scan" / f"{spec['clip']}.csv")
    window, wanted = round(spec["gap"] * fps), []
    for low, high in spec["stretches"]:
        a, b = round(low * fps), min(round(high * fps), len(sharp))
        for i in pick(sharp[a:b], np.zeros(b - a), 1.0, window, window):
            if all(abs(a + i - u) > window // 3 for u in used):
                wanted.append(a + i)
    names = extract(video, sorted(wanted), len(times), work / "images", 1600)
    times.update({n: [video.name, round(i / fps, 3)] for n, i in zip(names, sorted(wanted))})
    times_file.write_text(json.dumps(times))
    (work / "extra.txt").write_text("\n".join(names) + "\n")
    print(f"{len(names)} extra frames")
    return names


def pair_list(times: dict, spec: dict, reach: int = 14, thin: int = 3) -> list[tuple[str, str]]:
    clip = spec["clip"]
    walk = sorted((t, n) for n, (c, t) in times.items() if c.startswith(clip))
    inside = lambda t: any(a <= t <= b for a, b in spec["stretches"])
    pairs = set()
    for k, (t, n) in enumerate(walk):
        for t2, n2 in walk[k + 1:k + 1 + reach]:
            if (inside(t) or inside(t2)) and t2 - t < 8:
                pairs.add((n, n2))
    weak = [(t, n) for t, n in walk if inside(t)][::thin]
    others = [n for n, (c, t) in times.items() if any(c.startswith(o) and a <= t <= b for o, a, b in spec["seen_from"]) and not (c.startswith(clip) and inside(t))]
    for k, (t, n) in enumerate(weak):
        pairs.update((n, o) for o in others)
        pairs.update((n, n2) for t2, n2 in weak[k + 1:] if t2 - t >= 8)
    return sorted(pairs)


def forget_false_links(db: Path, times: dict, spec: dict) -> int:
    inside = lambda n: times[n][0].startswith(spec["clip"]) and any(a <= times[n][1] <= b for a, b in spec["stretches"])
    with sqlite3.connect(db) as con:
        names = dict(con.execute("select image_id, name from images"))
        drop = []
        for (pid,) in con.execute("select pair_id from matches").fetchall():
            a, b = names[(pid - pid % PAIR) // PAIR], names[pid % PAIR]
            near = times[a][0] == times[b][0] and abs(times[a][1] - times[b][1]) < 8
            if (inside(a) or inside(b)) and not near:
                drop.append((pid,))
        for table in ("matches", "two_view_geometries"):
            con.executemany(f"delete from {table} where pair_id = ?", drop)
    return len(drop)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("clips", "work", "db", "spec"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--step", choices=["extract", "match", "all"], default="all")
    args = ap.parse_args()
    spec = json.loads(args.spec.read_text())
    if args.step != "match":
        add_frames(args.clips, args.work, spec)
    if args.step == "extract":
        return
    times = json.loads((args.work / "frame_times.json").read_text())
    print(forget_false_links(args.db, times, spec), "false links removed")
    with sqlite3.connect(args.db) as con:
        camera = con.execute("select camera_id from images where name = ?", (next(n for n, (c, _) in times.items() if c.startswith(spec["clip"])),)).fetchone()[0]
    pairs = pair_list(times, spec)
    (args.work / "extra_pairs.txt").write_text("".join(f"{a} {b}\n" for a, b in pairs))
    print(len(pairs), "pairs to match", flush=True)
    with (args.work / "densify.log").open("w") as log:
        for cmd in (["feature_extractor", "--image_path", args.work / "images", "--image_list_path", args.work / "extra.txt",
                     "--ImageReader.existing_camera_id", camera, "--SiftExtraction.max_num_features", 8192],
                    ["matches_importer", "--match_list_path", args.work / "extra_pairs.txt", "--match_type", "pairs"]):
            subprocess.run([str(COLMAP), cmd[0], "--database_path", str(args.db), *map(str, cmd[1:])], check=True, stdout=log, stderr=log)
            print("done:", cmd[0], flush=True)


if __name__ == "__main__":
    main()
