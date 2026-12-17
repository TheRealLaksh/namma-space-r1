"""Sharpness of video frames, and which ones are motion-blurred compared with their neighbours in time.

Usage:
  python pipeline/blur_scores.py pick <clip> <first_name_number> <out_dir> [--per-second 3] [--fast-per-second 6]
      Reads every frame of a clip, keeps the sharpest frame in each short window (about 3 per second, about 6 where the
      camera moves fast), drops picks much softer than the frames around them, and cuts the kept ones at 1600 px (for
      feature matching) and 2560 px (for training) exactly like sharper_set.py (area scaling, bgr24, JPEG 97).
  python pipeline/blur_scores.py old <images_dir> <frame_times.json> <out.json> [--ratio 0.55]
      Scores every training frame and lists the ones much softer than their time neighbours in the same clip.

Sharpness = variance of the Laplacian of a grey copy 960 px wide. Nothing is sharpened or changed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

SMALL = (960, 540)


def sharpness(grey: np.ndarray) -> float:
    return float(cv2.Laplacian(grey, cv2.CV_64F).var())


def relative(scores: np.ndarray, times: np.ndarray, span: float = 1.5) -> np.ndarray:
    """Each score divided by the median score of the frames within `span` seconds (itself excluded)."""
    out = np.ones(len(scores))
    for k, t in enumerate(times):
        near = (np.abs(times - t) <= span) & (np.arange(len(times)) != k)
        if near.sum() >= 2:
            out[k] = scores[k] / max(np.median(scores[near]), 1e-6)
    return out


def read_small(clip: Path):
    """Yields (index, grey 960x540) for every frame of the clip."""
    w, h = SMALL
    proc = subprocess.Popen(["ffmpeg", "-v", "fatal", "-hwaccel", "cuda", "-i", str(clip), "-vf", f"scale={w}:{h}:flags=area,format=gray",
                             "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    n = 0
    while True:
        raw = proc.stdout.read(w * h)
        if len(raw) < w * h:
            break
        yield n, np.frombuffer(raw, np.uint8).reshape(h, w)
        n += 1
    proc.wait()


def choose(scores: np.ndarray, motion: np.ndarray, fps: float, per_second: float, fast_per_second: float, fast: float) -> list[int]:
    """Sharpest frame of each window; windows are shorter where the picture moves more than `fast` px per frame."""
    picks, n = [], 0
    slow_len, fast_len = max(1, round(fps / per_second)), max(1, round(fps / fast_per_second))
    while n < len(scores):
        size = fast_len if np.median(motion[n:n + slow_len]) > fast else slow_len
        window = np.arange(n, min(n + size, len(scores)))
        picks.append(int(window[np.argmax(scores[window])]))
        n += size
    return picks


def cut(clip: Path, wanted: dict[int, str], out: Path, width: int) -> int:
    """Same cut as sharper_set.cut, without brightness gains."""
    import sharper_set
    out.mkdir(parents=True, exist_ok=True)
    return sharper_set.cut(clip, wanted, out, width, {})


def pick(args) -> None:
    grey_prev, scores, motion = None, [], []
    for n, grey in read_small(args.clip):
        scores.append(sharpness(grey))
        if grey_prev is None:
            motion.append(0.0)
        else:
            a, b = (cv2.resize(x, (240, 135), interpolation=cv2.INTER_AREA).astype(np.float32) for x in (grey_prev, grey))
            (dx, dy), _ = cv2.phaseCorrelate(a, b)
            motion.append(float(np.hypot(dx, dy) * 4))                  # in 960 px units
        grey_prev = grey
    scores, motion = np.array(scores), np.array(motion)
    fps = 30.0
    picks = choose(scores, motion, fps, args.per_second, args.fast_per_second, args.fast)
    times = np.arange(len(scores)) / fps
    rel = relative(scores[picks], times[picks])
    kept = [p for p, r in zip(picks, rel) if r >= args.ratio]
    names = {p: f"frame_{args.first + k:05d}.jpg" for k, p in enumerate(kept)}
    args.out.mkdir(parents=True, exist_ok=True)
    got_small = cut(args.clip, names, args.out / "small", 1600)
    got_large = cut(args.clip, names, args.out / "large", 2560)
    report = {"clip": args.clip.name, "frames": len(scores), "picked": len(picks), "kept": len(kept), "cut": [got_small, got_large],
              "median_sharpness": float(np.median(scores)), "median_motion_px": float(np.median(motion)),
              "names": {names[p]: [args.clip.name, round(p / fps, 3), round(float(scores[p]), 1)] for p in kept},
              "dropped_soft": [[round(p / fps, 3), round(float(r), 2)] for p, r in zip(picks, rel) if r < args.ratio]}
    (args.out / f"pick_{args.clip.stem}.json").write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k not in ("names", "dropped_soft")}), flush=True)


def old(args) -> None:
    times = json.loads(args.times.read_text())
    files = sorted(args.images.glob("*.jpg"))

    def score(f: Path) -> tuple[float, float]:
        grey = cv2.resize(cv2.imread(str(f), cv2.IMREAD_GRAYSCALE), SMALL, interpolation=cv2.INTER_AREA)
        coarse = cv2.resize(grey, (SMALL[0] // 4, SMALL[1] // 4), interpolation=cv2.INTER_AREA)
        fine = sharpness(grey)
        return fine, fine / max(sharpness(coarse), 1e-6)               # detail share: blur lowers it, a plain wall does not

    with ThreadPoolExecutor(8) as pool:
        both = dict(zip((f.name for f in files), pool.map(score, files)))
    values = {n: b[0] for n, b in both.items()}
    detail = {n: b[1] for n, b in both.items()}
    by_clip: dict[str, list[str]] = {}
    for name in values:
        by_clip.setdefault(times[name][0], []).append(name)
    result = {}
    for clip, names in by_clip.items():
        names.sort(key=lambda n: times[n][1])
        s, t = np.array([values[n] for n in names]), np.array([times[n][1] for n in names])
        rel, rel_detail = relative(s, t), relative(np.array([detail[n] for n in names]), t)
        for n, r, q, tt in zip(names, rel, rel_detail, t):
            result[n] = {"clip": clip, "t": tt, "sharpness": round(values[n], 1), "relative": round(float(r), 3),
                         "detail": round(detail[n], 4), "relative_detail": round(float(q), 3),
                         "soft": bool(r < args.ratio and q < args.detail_ratio)}
    args.out.write_text(json.dumps(result, indent=0))
    soft = [n for n, v in result.items() if v["soft"]]
    print(json.dumps({"scored": len(result), "soft": len(soft)}))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("clip", type=Path)
    p.add_argument("first", type=int)
    p.add_argument("out", type=Path)
    p.add_argument("--per-second", type=float, default=3)
    p.add_argument("--fast-per-second", type=float, default=6)
    p.add_argument("--fast", type=float, default=12, help="px per frame at 960 px counted as fast")
    p.add_argument("--ratio", type=float, default=0.6, help="picks softer than this share of their neighbours are dropped")
    o = sub.add_parser("old")
    o.add_argument("images", type=Path)
    o.add_argument("times", type=Path)
    o.add_argument("out", type=Path)
    o.add_argument("--ratio", type=float, default=0.5, help="sharpness share of the time neighbours")
    o.add_argument("--detail-ratio", type=float, default=0.75, help="fine-to-coarse detail share of the time neighbours")
    args = ap.parse_args()
    pick(args) if args.cmd == "pick" else old(args)


if __name__ == "__main__":
    main()
