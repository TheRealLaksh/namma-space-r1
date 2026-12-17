"""Make the capture-examples picture and the short raw excerpt used in the abstract and the video.

Usage: python scripts/make_capture_examples.py <raw_capture folder or video> [--frames 4] [--excerpt-start 5 --excerpt-seconds 12]
Writes docs/figs/capture_examples.jpg (a labelled row of frames spread evenly over the REAL raw videos, HDR shown in
standard colour) and
video/capture_excerpt_r2.mp4 (a short 720p excerpt of the first clip, for the narrated video). Nothing is generated or
retouched: frames are cut straight from the files you filmed, and the raw files are only read.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from extract_frames import TONEMAP, is_hdr  # noqa: E402


def frame_at(video: Path, seconds: float, hdr: bool) -> np.ndarray | None:
    """One 640 px wide frame of the raw video, with HDR phone video shown in standard colour."""
    vf = (TONEMAP + "," if hdr else "") + "scale=640:-2"
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{seconds:.2f}", "-i", str(video), "-frames:v", "1", "-vf", vf,
                          "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True).stdout
    return cv2.imdecode(np.frombuffer(out, np.uint8), cv2.IMREAD_COLOR) if out else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--frames", type=int, default=4, help="the sample abstract shows 3 to 4")
    ap.add_argument("--times", type=float, nargs="*", default=None, help="seconds into the capture to cut instead of even spacing")
    ap.add_argument("--excerpt-start", type=float, default=5)
    ap.add_argument("--excerpt-seconds", type=float, default=12)
    args = ap.parse_args()

    videos = sorted((p for p in args.source.iterdir() if p.suffix.lower() in (".mp4", ".mov")), key=lambda p: p.name.lower()) \
        if args.source.is_dir() else [args.source]
    clips = []
    for v in videos:
        cap = cv2.VideoCapture(str(v))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        clips.append((v, fps, cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps))
        cap.release()
    total = sum(c[2] for c in clips)
    if not clips or total <= 0:
        sys.exit(f"no readable video in {args.source}")
    tiles = []
    wanted = args.times or [total * (i + 0.5) / args.frames for i in range(args.frames)]
    for t in wanted:
        for v, fps, seconds in clips:
            if t < seconds:
                break
            t -= seconds
        img = frame_at(v, t, is_hdr(v))
        if img is None:
            continue
        label = f"{v.stem}  {int(t // 60)}:{int(t % 60):02d}"
        cv2.rectangle(img, (0, 0), (min(640, 14 + 14 * len(label)), 32), (14, 17, 22), -1)
        cv2.putText(img, label, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(img)
    if not tiles:
        sys.exit("could not read any frame")
    cols = len(tiles) if len(tiles) <= 4 else 3
    h = max(t.shape[0] for t in tiles)
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.full((rows * h + (rows - 1) * 6, cols * 640 + (cols - 1) * 6, 3), 255, np.uint8)
    for k, tile in enumerate(tiles):
        y, x = (k // cols) * (h + 6), (k % cols) * 646
        sheet[y:y + tile.shape[0], x:x + 640] = tile
    out = ROOT / "docs" / "figs" / "capture_examples.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print("wrote", out, f"({len(tiles)} frames from {len(clips)} clip(s), {total:.0f} s)")

    clip = ROOT / "video" / "capture_excerpt_r2.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    start = min(args.excerpt_start, max(0.0, clips[0][2] - args.excerpt_seconds))
    vf = (TONEMAP + "," if is_hdr(videos[0]) else "") + "scale=1280:-2"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(args.excerpt_seconds), "-i", str(videos[0]),
                    "-vf", vf, "-an", "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p", str(clip)], check=True)
    print("wrote", clip)


if __name__ == "__main__":
    main()
