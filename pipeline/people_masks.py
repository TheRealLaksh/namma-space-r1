"""Find people in the chosen frames, so that training ignores them.

Usage (needs torch, so it runs in a venv that has it): python pipeline/people_masks.py <images_dir> <out_dir> [--least 0.002]
                                                                        [--times frame_times.json --distant R01:684-732 ...]

Robust Video Matting (GPL-3.0, Lin et al.) gives the outline of people in each frame. Someone who stands in one part of a
walkthrough and is gone in another leaves a ghost in a static model. For each frame with a person larger than `--least` of
the picture, <out_dir>/<frame>.png is written: 255 train, 0 ignore. `--distant` names moments (clip:from-to, seconds) with people far away: those frames are
looked at in full resolution, in overlapping tiles, and much smaller outlines count. The frames are not changed, and nothing is painted in.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch

HUB = Path.home() / ".cache/torch/hub"


def outline(alpha: np.ndarray, least: float) -> np.ndarray | None:
    """Solid person regions, grown a little to cover soft edges and shadows; None when there is nobody."""
    solid = (alpha > 0.6).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid)
    keep = [k for k in range(1, count) if stats[k, cv2.CC_STAT_AREA] >= least * alpha.size]
    if not keep:
        return None
    return cv2.dilate(np.isin(labels, keep).astype(np.uint8), np.ones((19, 19), np.uint8))


def alpha_of(model, picture: np.ndarray, ratio: float) -> np.ndarray:
    x = torch.from_numpy(picture).cuda().permute(2, 0, 1)[None].float() / 255
    return model(x, None, None, None, None, downsample_ratio=ratio)[1][0, 0].cpu().numpy()


def alpha_tiles(model, picture: np.ndarray, tile: tuple[int, int] = (450, 800)) -> np.ndarray:
    """The picture in half-overlapping tiles, each enlarged, so that a person 60 pixels high is found."""
    h, w = picture.shape[:2]
    total = np.zeros((h, w), np.float32)
    for y in range(0, h - tile[0] + 1, tile[0] // 2):
        for x in range(0, w - tile[1] + 1, tile[1] // 2):
            part = cv2.resize(picture[y:y + tile[0], x:x + tile[1]], (1280, 720), interpolation=cv2.INTER_CUBIC)
            found = cv2.resize(alpha_of(model, part, 0.5), (tile[1], tile[0]), interpolation=cv2.INTER_AREA)
            total[y:y + tile[0], x:x + tile[1]] = np.maximum(total[y:y + tile[0], x:x + tile[1]], found)
    return total


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("images", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--least", type=float, default=0.002)
    ap.add_argument("--only", nargs="*", type=Path, default=[], help="files listing the frames to look at (default: all)")
    ap.add_argument("--times", type=Path)
    ap.add_argument("--distant", nargs="*", default=[])
    args = ap.parse_args()
    times = json.loads(args.times.read_text()) if args.times else {}
    moments = [(m.split(":")[0], *map(float, m.split(":")[1].split("-"))) for m in args.distant]
    far = lambda name: any(times[name][0].startswith(c) and a <= times[name][1] <= b for c, a, b in moments)
    args.out.mkdir(parents=True, exist_ok=True)
    model = torch.hub.load(str(HUB / "PeterL1n_RobustVideoMatting_master"), "resnet50", source="local", pretrained=False)
    model.load_state_dict(torch.load(HUB / "checkpoints/rvm_resnet50.pth", map_location="cpu", weights_only=True))
    model = model.cuda().eval()
    record = args.out.parent / "people.json"
    only = {n for f in args.only for n in f.read_text().split()}
    found = json.loads(record.read_text()) if only and record.exists() else {}
    with torch.inference_mode():
        for path in sorted(args.images.glob("*.jpg")):
            if only and path.name not in only:
                continue
            picture = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
            small = cv2.resize(picture, (960, 540), interpolation=cv2.INTER_AREA)
            mask = outline(alpha_of(model, small, 0.5), args.least)
            if moments and far(path.name):
                close = outline(cv2.resize(alpha_tiles(model, picture), (960, 540), interpolation=cv2.INTER_AREA), 0.0002)
                if close is not None:
                    mask = close if mask is None else np.maximum(mask, close)
            if mask is not None:
                full = cv2.resize(mask, (picture.shape[1], picture.shape[0]), interpolation=cv2.INTER_NEAREST)
                cv2.imwrite(str(args.out / f"{path.stem}.png"), np.where(full > 0, 0, 255).astype(np.uint8))
                found[path.stem] = round(float(full.mean()), 4)
    record.write_text(json.dumps(found))
    print(f"people in {len(found)} frames")


if __name__ == "__main__":
    main()
