"""The same solved training set again with larger pictures, cut fresh from the original 4K video.

Usage: python pipeline/sharper_set.py <clips_dir> <frame_times.json> <solved sparse> <old dataset> <light.json> <new dataset> [--width 2560]

Cameras are solved on 1600 px frames. Once they are known, the pictures can be cut again larger: every camera is scaled with
its picture, the brightness gains measured before are applied, and the masks are enlarged. Nothing is sharpened or invented.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
COLMAP = ROOT / "tools/colmap/app/bin/colmap.exe"


def any_of(numbers: list[int]) -> str:
    """One ffmpeg test that is true for these frame numbers (written as a tree: a flat list is too deep for ffmpeg)."""
    half = len(numbers) // 2
    return f"eq(n,{numbers[0]})" if not half else f"({any_of(numbers[:half])}+{any_of(numbers[half:])})"


def cut(video: Path, wanted: dict[int, str], out: Path, width: int, gains: dict) -> int:
    """Writes the wanted frame numbers of one clip; returns how many came out."""
    height, order = width * 9 // 16, sorted(wanted)
    script = out.parent / f"cut_{video.stem}.txt"
    script.write_text(f"select='{any_of(order)}',scale={width}:{height}:flags=area,format=bgr24")
    proc = subprocess.Popen(["ffmpeg", "-v", "fatal", "-hwaccel", "cuda", "-i", str(video), "-/vf", str(script), "-fps_mode", "passthrough",
                             "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    done = 0
    for n in order:
        raw = proc.stdout.read(width * height * 3)
        if len(raw) < width * height * 3:
            break
        picture, name = np.frombuffer(raw, np.uint8).reshape(height, width, 3), wanted[n]
        gain = np.clip(np.array(gains.get(name, [0, 0, 0])), -0.45, 0.45)
        table = np.clip(np.arange(256)[:, None] * np.exp(-gain)[None] + 0.5, 0, 255).astype(np.uint8)
        cv2.imwrite(str(out / name), cv2.LUT(picture, table[:, None, :]), [cv2.IMWRITE_JPEG_QUALITY, 97])
        done += 1
    proc.wait()
    return done


def main() -> None:
    import pycolmap

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("clips", "times", "solved", "old", "light", "new"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--width", type=int, default=2560)
    args = ap.parse_args()
    rec = pycolmap.Reconstruction(str(args.solved))
    names = {i.name for i in rec.images.values()}
    times, gains = json.loads(args.times.read_text()), json.loads(args.light.read_text())["gains_bgr"]
    clips: dict[str, dict[int, str]] = {}
    for name in names:
        clip, second = times[name]
        clips.setdefault(clip, {})[round(second * 30)] = name
    work = args.new.parent / "cut"
    work.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        counts = list(pool.map(lambda c: cut(args.clips / c, clips[c], work, args.width, gains), clips))
    print(json.dumps({"wanted": len(names), "cut": sum(counts)}), flush=True)

    for camera in rec.cameras.values():
        ratio = args.width / camera.width
        camera.rescale(args.width, args.width * 9 // 16)
    for image in rec.images.values():
        for p in image.points2D:
            p.xy = p.xy * ratio
    sparse = args.new.parent / "sparse_large"
    sparse.mkdir(exist_ok=True)
    rec.write(str(sparse))
    args.new.mkdir(exist_ok=True)
    subprocess.run([str(COLMAP), "image_undistorter", "--image_path", str(work), "--input_path", str(sparse), "--output_path", str(args.new),
                    "--output_type", "COLMAP", "--jpeg_quality", "97"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    first = cv2.imread(str(next((args.new / "images").glob("*.jpg"))))
    (args.new / "masks").mkdir(exist_ok=True)
    for f in (args.old / "masks").glob("*.png"):
        mask = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
        cv2.imwrite(str(args.new / "masks" / f.name), cv2.resize(mask, (first.shape[1], first.shape[0]), interpolation=cv2.INTER_NEAREST))
    print(json.dumps({"size": [first.shape[1], first.shape[0]], "pictures": len(list((args.new / "images").glob("*.jpg")))}))


if __name__ == "__main__":
    main()
