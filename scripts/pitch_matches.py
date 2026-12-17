"""Real frame beside the model's own view of it, from frames that were kept out of training.

Usage: python scripts/pitch_matches.py <eval folder> <dataset images> <frame_times.json> <out folder> R01:124 R05:409 ...
For each moment the nearest unseen frame is used; nothing is retouched.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

renders, images, times, out = Path(sys.argv[1]), Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text()), Path(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)
have = {p.stem: p for p in renders.glob("*.png")}
for k, spec in enumerate(sys.argv[5:], start=1):
    clip, t = spec.split(":")
    stem = min((s for s in have if times[s + ".jpg"][0].startswith(clip)), key=lambda s: abs(times[s + ".jpg"][1] - float(t)))
    model, real = cv2.imread(str(have[stem])), cv2.imread(str(images / f"{stem}.jpg"))
    real = cv2.resize(real, (model.shape[1], model.shape[0]), interpolation=cv2.INTER_AREA)
    score = 10 * np.log10(65025 / ((model.astype(float) - real) ** 2).mean())
    h, w = model.shape[:2]
    cut = slice(int(0.06 * w), int(0.94 * w))
    gap = np.full((h, 10, 3), (22, 17, 14), np.uint8)
    cv2.imwrite(str(out / f"match{k}.jpg"), np.hstack([real[:, cut], gap, model[:, cut]]), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(f"match{k}: {clip} {times[stem + '.jpg'][1]:.0f} s, {score:.1f} dB")
