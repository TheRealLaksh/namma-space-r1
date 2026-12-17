"""Pick frames by camera movement instead of by the clock, for long captures.

Usage: python pipeline/select_frames.py <clips_dir> <workdir> [--target 2800] [--width 1600]
                                        [--min-gap 0.2] [--max-gap 1.5] [--scan-dir <dir>] [--dry-run]

Evenly spaced frames waste half of a long video on moments where the camera holds still and leave too little overlap
where it turns quickly. Every frame of every clip is measured once (sharpness, and how far the picture moved since the
frame before). A new window starts when the picture has moved a set share of its width, and the sharpest frame of each
window is kept. The share is chosen so that the total comes out near --target. Output is what run_all.py expects:
<workdir>/images/frame_00000.jpg ... in filming order and <workdir>/clips/NN_name.txt, one frame list per clip.
The videos are only read.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

W, H = 960, 540


def scan(video: Path, out: Path) -> None:
    """Sharpness and picture movement of every frame, written to a small CSV."""
    proc = subprocess.Popen(["ffmpeg", "-v", "fatal", "-hwaccel", "cuda", "-i", str(video), "-vf", f"scale={W}:{H}:flags=area,format=gray",
                             "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    rows, prev = [], None
    while len(raw := proc.stdout.read(W * H)) == W * H:
        grey = np.frombuffer(raw, np.uint8).reshape(H, W)
        small = cv2.resize(grey, (W // 4, H // 4), interpolation=cv2.INTER_AREA).astype(np.float32)
        (dx, dy), resp = cv2.phaseCorrelate(prev, small) if prev is not None else ((0.0, 0.0), 1.0)
        rows.append((len(rows), round(float(cv2.Laplacian(grey, cv2.CV_32F).var()), 1), round(dx * 4, 2), round(dy * 4, 2), round(resp, 3)))
        prev = small
    with out.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["i", "lap", "dx", "dy", "resp"])
        writer.writerows(rows)


def read_scan(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """(sharpness, movement per frame as a share of the picture width)."""
    with path.open() as handle:
        rows = list(csv.DictReader(handle))
    sharp = np.array([float(r["lap"]) for r in rows])
    move = np.hypot([float(r["dx"]) for r in rows], [float(r["dy"]) for r in rows]) / W
    return sharp, np.clip(move, 0.0, 0.05)                        # a lost match can report a jump of half a picture


def pick(sharp: np.ndarray, move: np.ndarray, share: float, shortest: int, longest: int) -> list[int]:
    """Index of the sharpest frame in each window; a window ends after `share` of movement or `longest` frames."""
    kept, start, travelled = [], 0, 0.0
    for i in range(len(sharp)):
        travelled += move[i]
        length = i - start + 1
        if (travelled >= share and length >= shortest) or length >= longest or i == len(sharp) - 1:
            kept.append(start + int(np.argmax(sharp[start:i + 1])))
            start, travelled = i + 1, 0.0
    return kept


def choose_share(scans: list, target: int, shortest: int, longest: int) -> float:
    """The movement share that gives about `target` frames over all clips (more share = fewer frames)."""
    low, high = 0.005, 1.0
    for _ in range(30):
        mid = (low + high) / 2
        if sum(len(pick(s, m, mid, shortest, longest)) for s, m in scans) > target:
            low = mid
        else:
            high = mid
    return high


def extract(video: Path, wanted: list[int], first: int, images: Path, width: int) -> list[str]:
    """Write the chosen frames of one clip in a single pass."""
    keep, names = set(wanted), []
    height = round(width * 9 / 16 / 2) * 2
    proc = subprocess.Popen(["ffmpeg", "-v", "fatal", "-hwaccel", "cuda", "-i", str(video), "-vf",
                             f"scale={width}:{height}:flags=area,format=bgr24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                            stdout=subprocess.PIPE)
    size, i = width * height * 3, 0
    while len(raw := proc.stdout.read(size)) == size:
        if i in keep:
            names.append(f"frame_{first + len(names):05d}.jpg")
            cv2.imwrite(str(images / names[-1]), np.frombuffer(raw, np.uint8).reshape(height, width, 3), [cv2.IMWRITE_JPEG_QUALITY, 96])
        i += 1
    if len(names) != len(wanted):
        raise SystemExit(f"{video.name}: {len(names)} of {len(wanted)} frames written")
    return names


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clips", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--target", type=int, default=2800)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--min-gap", type=float, default=0.2, help="seconds")
    ap.add_argument("--max-gap", type=float, default=1.5, help="seconds")
    ap.add_argument("--scan-dir", type=Path, default=None, help="where the per-frame measurements are kept")
    ap.add_argument("--dry-run", action="store_true", help="only print how many frames each clip would give")
    args = ap.parse_args()

    videos = sorted((p for p in args.clips.iterdir() if p.suffix.lower() in (".mp4", ".mov")), key=lambda p: p.name.lower())
    if not videos:
        raise SystemExit(f"no .mp4 or .mov in {args.clips}")
    scans_dir = args.scan_dir or args.work / "scan"
    scans_dir.mkdir(parents=True, exist_ok=True)
    for video in videos:
        if not (scans_dir / f"{video.stem}.csv").exists():
            scan(video, scans_dir / f"{video.stem}.csv")
    scans = [read_scan(scans_dir / f"{v.stem}.csv") for v in videos]
    shortest, longest = max(1, round(args.min_gap * args.fps)), round(args.max_gap * args.fps)
    share = choose_share(scans, args.target, shortest, longest)
    picks = [pick(s, m, share, shortest, longest) for s, m in scans]
    for video, chosen in zip(videos, picks):
        gaps = np.diff(chosen) / args.fps
        print(f"{video.name}: {len(chosen)} frames, gap median {np.median(gaps):.2f} s, longest {gaps.max():.2f} s")
    print(f"total {sum(map(len, picks))} frames, one per {100 * share:.1f} % of picture width moved")
    if args.dry_run:
        return
    images, lists = args.work / "images", args.work / "clips"
    for folder in (images, lists):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    first, record = 0, {}
    for k, (video, chosen) in enumerate(zip(videos, picks)):
        names = extract(video, chosen, first, images, args.width)
        (lists / f"{k:02d}_{video.stem}.txt").write_text("\n".join(names) + "\n")
        record.update({name: [video.name, round(i / args.fps, 3)] for name, i in zip(names, chosen)})
        first += len(names)
    (args.work / "frame_times.json").write_text(json.dumps(record))
    print(f"{first} frames in {images}")


if __name__ == "__main__":
    main()
