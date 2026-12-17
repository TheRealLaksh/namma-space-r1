"""Measured reconstruction quality: compare the renders Brush saved for held-out frames with the real frames.

Usage: python pipeline/eval_renders.py <eval_render_dir> <images_dir> [--report eval_report.json]

Brush never trains on the held-out frames (--eval-split-every), so these numbers show how well the model predicts views
it has not seen. They describe the trained model before cleaning and web packing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return 99.0 if mse == 0 else 10 * np.log10(255.0 ** 2 / mse)


def ssim(a: np.ndarray, b: np.ndarray, use: np.ndarray | None = None) -> float:
    """Mean structural similarity on grey images with the usual 11 x 11 Gaussian window."""
    a, b = (cv2.cvtColor(x, cv2.COLOR_BGR2GRAY).astype(np.float64) for x in (a, b))
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)
    mu_a, mu_b = blur(a), blur(b)
    var_a, var_b, cov = blur(a * a) - mu_a ** 2, blur(b * b) - mu_b ** 2, blur(a * b) - mu_a * mu_b
    score = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (var_a + var_b + c2))
    return float(score.mean() if use is None else score[use].mean())


def evaluate(renders: Path, images: Path) -> dict:
    """Scores every render against its frame; pixels a training mask excludes (masks/ next to images/) do not count."""
    masks = images.parent / "masks"
    scores, partly = [], 0
    for render_path in sorted(renders.glob("*.png")):
        matches = list(images.glob(render_path.stem + ".*"))
        if not matches:
            continue
        render, real = cv2.imread(str(render_path)), cv2.imread(str(matches[0]))
        if real.shape != render.shape:
            real = cv2.resize(real, (render.shape[1], render.shape[0]), interpolation=cv2.INTER_AREA)
        mask_path, use = masks / (render_path.stem + ".png"), None
        if mask_path.exists():
            mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
            use = cv2.resize(mask, (render.shape[1], render.shape[0]), interpolation=cv2.INTER_NEAREST) > 127
            if use.mean() < 0.2:                                   # almost the whole view is excluded
                continue
            partly += 1
            scores.append((psnr(render[use], real[use]), ssim(render, real, use)))
        else:
            scores.append((psnr(render, real), ssim(render, real)))
    if not scores:
        raise SystemExit(f"no render in {renders} matches a frame in {images}")
    p, s = np.array(scores).T
    return {"heldout_frames": len(scores), "frames_with_excluded_pixels": partly, "psnr_db_mean": round(float(p.mean()), 2),
            "psnr_db_median": round(float(np.median(p)), 2),
            "psnr_db_min": round(float(p.min()), 2), "ssim_mean": round(float(s.mean()), 3)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("renders", type=Path)
    ap.add_argument("images", type=Path)
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()
    result = evaluate(args.renders, args.images)
    print(json.dumps(result))
    if args.report:
        args.report.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
