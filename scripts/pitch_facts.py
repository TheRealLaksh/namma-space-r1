"""Writes the measured numbers of the chosen build into the slides and the script.

Usage: python scripts/pitch_facts.py <eval_report.json> <laptop stage folder>
"""
import json
import sys
from pathlib import Path

from plyfile import PlyData

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_log  # noqa: E402

WORDS = {30: "three million", 35: "three and a half million", 40: "four million", 45: "four and a half million", 50: "five million"}
report, stage = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
splats = len(PlyData.read(stage / "final.ply")["vertex"].data)
routes, stats = json.loads((stage / "nav_eval.json").read_text()), json.loads((stage / "nav.json").read_text())["stats"]
routes = routes.get("routes", routes)
assert routes["found"] == routes["pairsTried"], "some routes fail: the slides say all of them work"
half = round(splats / 5e5) * 5
psnr, pairs = f"{report['psnr_db_mean']:.1f}", f"{routes['pairsTried']:,}"
walks = sorted(Path("data/venue3_clips").glob("R0[1-5]_*"))          # the five 16 Dec walks the model is built from
seconds = round(sum(capture_log.probe(p)["seconds"] for p in walks))
filmed = f"{seconds // 60} min {seconds % 60} s"
Path("demo/present/facts.js").write_text("window.FACTS = " + json.dumps({
    "splats": f"{splats / 1e6:.1f} million", "area": f"{stats['navigable_m2']:.0f} m²", "psnr": f"{psnr} dB",
    "psnrNote": f"on {report['heldout_frames']} views it never trained on", "routes": f"{pairs} of {pairs}",
    "walks": f"One iPhone, {['no', 'one', 'two', 'three', 'four', 'five', 'six'][len(walks)]} walks, {filmed} of video"}, ensure_ascii=False) + ";\n", encoding="utf-8")
Path("demo/script/facts.json").write_text(json.dumps({"splats": f"about {WORDS[half]}", "psnr": psnr, "views": str(report["heldout_frames"]), "pairs": pairs}), encoding="utf-8")
print(Path("demo/present/facts.js").read_text(encoding="utf-8"), Path("demo/script/facts.json").read_text())
