"""Step 1 of automatic places: look at our own video frames and note every sign that can be read and every object found.

Usage (runs on the processor; needs rapidocr-onnxruntime, or torch + transformers):
    python scripts/auto_pois_scan.py signs   <frames.txt> <images_dir> <out.jsonl> [--part 0/4]
    python scripts/auto_pois_scan.py objects <frames.txt> <images_dir> <out.jsonl> [--part 0/2]

frames.txt: one frame name per line. Nothing here knows the hand-marked places. `signs` reads text (RapidOCR), on the whole
frame and not on chosen spots. `objects` asks an open-vocabulary detector (OWLv2, Apache-2.0) for the things any public building has.
One JSON line per frame: {"frame", "found": [[label or text, score, [x0, y0, x1, y1]], ...]}. A stopped run continues where it was.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import cv2

THINGS = {  # kind -> what the detector is asked for
    "extinguisher": ["a red fire extinguisher"],
    "hose": ["a fire hose cabinet"],
    "door": ["a closed door", "an open doorway"],
    "lift": ["elevator doors"],
    "counter": ["a reception counter"],
    "bin": ["a trash bin"],
    "seats": ["a row of auditorium seats"],
    "stage": ["a stage in an auditorium"],
    "screen": ["a large projection screen"],
    "steps": ["a staircase"],
    "railing": ["a glass railing"],
    "plan": ["an evacuation plan on a wall"],
    "toilet": ["a toilet sign"],
    "window": ["a control room window"],
}


def signs(picture, reader):
    result, _ = reader(picture)
    return [[text, round(float(score), 3), [round(float(v)) for v in (min(p[0] for p in box), min(p[1] for p in box), max(p[0] for p in box), max(p[1] for p in box))]]
            for box, text, score in (result or [])]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("signs", "objects"))
    ap.add_argument("frames", type=Path)
    ap.add_argument("images", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--threads", type=int, default=5)
    ap.add_argument("--least", type=float, default=0.12, help="objects below this score are not even written down")
    args = ap.parse_args()
    part, parts = map(int, args.part.split("/"))
    names = args.frames.read_text().split()[part::parts]
    done = {json.loads(line)["frame"] for line in args.out.read_text(encoding="utf-8").splitlines()} if args.out.exists() else set()
    if args.mode == "signs":
        from rapidocr_onnxruntime import RapidOCR
        reader = RapidOCR(intra_op_num_threads=args.threads, det_limit_side_len=1216, det_limit_type="max")
        look = lambda picture: signs(picture, reader)
    else:
        import torch
        from transformers import Owlv2ForObjectDetection, Owlv2Processor
        torch.set_num_threads(args.threads)
        where = "google/owlv2-base-patch16-ensemble"
        device = os.environ.get("AUTOPOI_DEVICE", "cpu")
        processor, model = Owlv2Processor.from_pretrained(where), Owlv2ForObjectDetection.from_pretrained(where).to(device).eval()
        asks = [(kind, words) for kind, several in THINGS.items() for words in several]

        def look(picture):
            inputs = processor(text=[[w for _, w in asks]], images=picture[:, :, ::-1].copy(), return_tensors="pt").to(device)
            with torch.inference_mode():
                output = model(**inputs)
            size = max(picture.shape[:2])                                # the detector sees the frame padded to a square
            scores, labels = output.logits[0].sigmoid().max(-1)
            keep = scores > args.least
            boxes = output.pred_boxes[0][keep].cpu().numpy() * size
            found = [[asks[int(k)][0], float(s), [float(x - w / 2), float(y - h / 2), float(x + w / 2), float(y + h / 2)]]
                     for k, s, (x, y, w, h) in zip(labels[keep], scores[keep], boxes)]
            kept = []
            for item in sorted(found, key=lambda f: -f[1]):              # one box per object and kind
                if all(item[0] != other[0] or overlap(item[2], other[2]) < 0.5 for other in kept):
                    kept.append(item)
            return [[k, round(s, 3), [round(v) for v in b]] for k, s, b in kept]

    with args.out.open("a", encoding="utf-8") as out:
        for name in names:
            if name in done:
                continue
            out.write(json.dumps({"frame": name, "found": look(cv2.imread(str(args.images / name)))}, ensure_ascii=False) + "\n")
            out.flush()


def overlap(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = max(w, 0) * max(h, 0)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both + 1e-9)


if __name__ == "__main__":
    main()
