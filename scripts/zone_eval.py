"""Held-out scores before and after a clean-up, grouped by the part of the venue the camera stood in, and a contact sheet.

Usage: python scripts/zone_eval.py <renders before> <renders after> <images dir> <sparse dir> <config.json> <zones.json>
           [--report out.json] [--sheet out.jpg] [--sheet-views 8]

Both render folders hold Brush's held-out renders (same frames, same renderer). PSNR and SSIM are measured against the
real frames (pixels a training mask excludes do not count), per frame, then averaged per room. "Changed pixels" are those
where before and after differ by more than 8 grey levels: the PSNR there shows whether what was removed was helping or
hurting the picture. "Detail" is the render's Laplacian variance as a share of the real frame's (1.0 = as sharp).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from build_navgrid import frame_transform  # noqa: E402
from eval_renders import psnr, ssim  # noqa: E402
from zone_clean import in_polygon  # noqa: E402


def detail(img: np.ndarray) -> float:
    """Fine detail: variance of the Laplacian of the grey picture (the render's share of the real frame's is reported)."""
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) + 1e-6


def camera_rooms(sparse: Path, cfg: dict, rooms: dict) -> dict:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse))
    s, F, off = frame_transform(cfg)
    out = {}
    for im in rec.images.values():
        c = s * np.asarray(im.projection_center()) @ F.T + off
        room = "other"
        for rid, poly in rooms.items():
            if in_polygon(np.array([c[0]]), np.array([c[2]]), poly)[0]:
                room = rid
                break
        out[Path(im.name).stem] = room
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("before", "after", "images", "sparse", "config", "zones"):
        ap.add_argument(a, type=Path)
    ap.add_argument("--report", type=Path); ap.add_argument("--sheet", type=Path); ap.add_argument("--sheet-views", type=int, default=8)
    args = ap.parse_args()
    rooms = json.loads(args.zones.read_text())["rooms"]
    where = camera_rooms(args.sparse, json.loads(args.config.read_text()), rooms)
    masks = args.images.parent / "masks"
    rows = []
    for bp in sorted(args.before.glob("*.png")):
        ap_ = args.after / bp.name
        real_p = next(iter(args.images.glob(bp.stem + ".*")), None)
        if not ap_.exists() or real_p is None:
            continue
        b, a, real = cv2.imread(str(bp)), cv2.imread(str(ap_)), cv2.imread(str(real_p))
        real = cv2.resize(real, (b.shape[1], b.shape[0]), interpolation=cv2.INTER_AREA)
        use = None
        mp = masks / (bp.stem + ".png")
        if mp.exists():
            use = cv2.resize(cv2.imread(str(mp), cv2.IMREAD_GRAYSCALE), (b.shape[1], b.shape[0]), interpolation=cv2.INTER_NEAREST) > 127
            if use.mean() < 0.2:
                continue
        sel = (lambda x: x[use]) if use is not None else (lambda x: x)
        changed = np.abs(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(int) - cv2.cvtColor(b, cv2.COLOR_BGR2GRAY).astype(int)) > 8
        if use is not None:
            changed &= use
        row = {"frame": bp.stem, "room": where.get(bp.stem, "other"),
               "psnr_before": psnr(sel(b), sel(real)), "psnr_after": psnr(sel(a), sel(real)),
               "ssim_before": ssim(b, real, use), "ssim_after": ssim(a, real, use), "changed_pct": 100 * float(changed.mean()),
               "detail_before": detail(b) / detail(real), "detail_after": detail(a) / detail(real)}
        if changed.sum() >= 200:
            row.update(changed_psnr_before=psnr(b[changed], real[changed]), changed_psnr_after=psnr(a[changed], real[changed]))
        rows.append(row)
    groups = {}
    for key in sorted({r["room"] for r in rows}) + ["all"]:
        rs = [r for r in rows if key == "all" or r["room"] == key]
        g = {"views": len(rs)}
        for m in ("psnr_before", "psnr_after", "ssim_before", "ssim_after", "changed_pct", "detail_before", "detail_after"):
            g[m] = round(float(np.mean([r[m] for r in rs])), 3 if "ssim" in m else 2)
        ch = [r for r in rs if "changed_psnr_before" in r]
        if ch:
            g["views_with_changes"] = len(ch)
            g["changed_psnr_before"] = round(float(np.mean([r["changed_psnr_before"] for r in ch])), 2)
            g["changed_psnr_after"] = round(float(np.mean([r["changed_psnr_after"] for r in ch])), 2)
        g["views_better"] = int(sum(r["psnr_after"] > r["psnr_before"] + 0.01 for r in rs))
        g["views_worse"] = int(sum(r["psnr_after"] < r["psnr_before"] - 0.01 for r in rs))
        groups[key] = g
        print(f"{key:<12} {g}")
    if args.report:
        args.report.write_text(json.dumps({"by_room": groups, "frames": rows}, indent=1, default=float))
    if args.sheet:
        pick = sorted(rows, key=lambda r: -r["changed_pct"])[: args.sheet_views]
        tiles = []
        for r in pick:
            real = cv2.imread(str(next(iter(args.images.glob(r["frame"] + ".*")))))
            b, a = cv2.imread(str(args.before / (r["frame"] + ".png"))), cv2.imread(str(args.after / (r["frame"] + ".png")))
            W, H = 480, 270
            real, b, a = (cv2.resize(x, (W, H), interpolation=cv2.INTER_AREA) for x in (real, b, a))
            diff = np.abs(a.astype(int) - b.astype(int)).sum(2) > 24
            hl = a.copy(); hl[diff] = (0.4 * hl[diff] + 0.6 * np.array([0, 0, 255])).astype(np.uint8)
            for img, label in ((real, f"real {r['frame']} ({r['room']})"), (b, f"before {r['psnr_before']:.2f} dB"),
                               (a, f"after {r['psnr_after']:.2f} dB"), (hl, f"removed: {r['changed_pct']:.1f} % px changed")):
                cv2.rectangle(img, (0, 0), (W, 26), (0, 0, 0), -1)
                cv2.putText(img, label, (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(np.hstack([real, b, a, hl]))
        args.sheet.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(args.sheet), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 85])
        print("wrote", args.sheet)


if __name__ == "__main__":
    main()
