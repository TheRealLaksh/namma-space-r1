"""Apply a measured scale factor to viewer/assets/config.json.

Usage: python pipeline/rescale_config.py viewer/assets/config.json <factor>

Open the viewer, press K, pick both ends of a known length (the 1.000 m floor marks of the capture SOP), type the real
length, and copy the command the viewer prints. The factor is real length / model length.

Everything measured in metres scales about the origin (model scale, offset, start, walking bounds). The eye height
stays what it is: it is a person's eye height, not a property of the model. After this, rebuild the navigation grid
(pipeline/build_navgrid.py) because cells and the agent radius are in metres.
"""
import json
import sys
from pathlib import Path


def rescale(cfg: dict, f: float) -> dict:
    if not 0.2 < f < 5:
        raise SystemExit(f"factor {f} is outside 0.2 to 5; check the measurement")
    out = dict(cfg)
    out["scale"] = cfg["scale"] * f
    out["offset"] = [v * f for v in cfg["offset"]]
    out["start"] = [v * f for v in cfg.get("start", [0, 0])]
    if cfg.get("bounds"):
        out["bounds"] = [v * f for v in cfg["bounds"]]
    out["scaleSource"] = "measured"
    out["scaleFactorApplied"] = cfg.get("scaleFactorApplied", 1.0) * f
    return out


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    path, f = Path(sys.argv[1]), float(sys.argv[2])
    cfg = json.loads(path.read_text())
    path.write_text(json.dumps(rescale(cfg, f), indent=2))
    print(f"scaled {path} by {f:.5f}; now run: python pipeline/build_navgrid.py <scene.ply> {path} <nav.json> --sparse <sparse/0>")


if __name__ == "__main__":
    main()
