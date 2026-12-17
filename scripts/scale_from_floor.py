"""True scale from floor points a known distance apart, marked on frames the camera solver placed.

Usage: python scripts/scale_from_floor.py <marks.json> <sparse_dir> [--config viewer/assets/config.json] [--report out.json]

marks.json: {"basis": "how the distances are known", "pairs": [{"frame": "frame_00360.jpg", "a": [u, v], "b": [u, v], "metres": 0.6}]}
Each pixel (on the undistorted frames in brush_dataset/images) is cast onto the floor plane that make_config.py finds, so
one frame with two floor points is enough. The median of the pairs is used; their spread shows how well they agree. With
--config the viewer configuration is rescaled (bounds and start position too) and its scale source is recorded.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import make_config  # noqa: E402
import rescale_config  # noqa: E402


def floor_hit(origin: np.ndarray, ray: np.ndarray, up: np.ndarray, floor: float) -> np.ndarray:
    """Where a viewing ray meets the plane up . p = floor."""
    along = ray @ up
    if along > -1e-6:
        raise ValueError("the marked pixel does not look down at the floor")
    return origin + ray * (floor - origin @ up) / along


def measure(marks: dict, sparse: Path) -> list[dict]:
    import pycolmap

    rec = pycolmap.Reconstruction(str(sparse))
    centres, ups, points = make_config.model_arrays(rec)[:3]
    frame = make_config.floor_frame(points, centres, ups)
    up, floor = frame["up"], frame["floor"]
    by_name = {i.name: i for i in rec.images.values()}
    out = []
    for pair in marks["pairs"]:
        im = by_name[pair["frame"]]
        cam = rec.cameras[im.camera_id]
        rotation = im.cam_from_world().rotation.matrix()
        points = []
        for key in ("a", "b"):
            x, y = cam.cam_from_img(np.asarray(pair[key], float))
            points.append(floor_hit(im.projection_center(), rotation.T @ np.array([x, y, 1.0]), up, floor))
        units = float(np.linalg.norm(points[1] - points[0]))
        out.append({**pair, "model_units": round(units, 4), "metres_per_unit": round(pair["metres"] / units, 5)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("marks", type=Path)
    ap.add_argument("sparse", type=Path)
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()
    marks = json.loads(args.marks.read_text(encoding="utf-8"))
    pairs = measure(marks, args.sparse)
    values = np.array([p["metres_per_unit"] for p in pairs])
    scale = float(np.median(values))
    spread = float(100 * (values.max() - values.min()) / scale)
    result = {"basis": marks["basis"], "metres_per_unit": round(scale, 5), "spread_pct": round(spread, 2), "pairs": pairs}
    print(json.dumps({k: v for k, v in result.items() if k != "pairs"}))
    for p in pairs:
        print(f"  {p['frame']}  {p['metres']} m = {p['model_units']} units -> {p['metres_per_unit']} m/unit")
    if args.config:
        cfg = json.loads(args.config.read_text())
        factor = scale / cfg["scale"]
        cfg = rescale_config.rescale(cfg, factor)
        cfg["scaleSource"] = marks["basis"]
        args.config.write_text(json.dumps(cfg, indent=2))
        result["applied_factor"] = round(factor, 5)
        print(f"config rescaled by {factor:.4f}")
    if args.report:
        args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
