"""Writes the measured numbers of the chosen model into docs/README_finals.md (the public finals branch README).

Usage: .venv/Scripts/python.exe scripts/readme_finals_facts.py [--facts docs/finals_model.json] [--scale data/venue3/scale3.json]

The numbers come from docs/finals_model.json (written by docs/finals_facts.py from the model's own files), the same file the
finals abstract reads, so README and abstract always agree. Only the results table, the web size line and the doors row
are rewritten; everything else in the README stays as it is.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "docs" / "README_finals.md"


def tracked(path: str) -> bool:
    return bool(subprocess.run(["git", "-C", str(ROOT), "ls-files", path], capture_output=True, text=True).stdout.strip())


def row(text: str, label: str, value: str, source: str) -> str:
    pattern = re.compile(rf"^\| {re.escape(label)} \|.*\|$", re.M)
    if not pattern.search(text):
        sys.exit(f"README_finals.md has no '{label}' row")
    return pattern.sub(lambda _: f"| {label} | {value} | {source} |", text, count=1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--facts", type=Path, default=ROOT / "docs" / "finals_model.json")
    ap.add_argument("--scale", type=Path, default=ROOT / "data" / "venue3" / "scale3.json")
    args = ap.parse_args()
    m = json.loads(args.facts.read_text(encoding="utf-8"))
    scale = json.loads(args.scale.read_text(encoding="utf-8"))
    ho, nav, routes, places = m["heldout"], m["nav"], m["nav_eval"]["routes"], m["nav_eval"]["places"]
    hi, web = m["splats_laptop"], m["splats_web"]
    text = README.read_text(encoding="utf-8")
    text = row(text, "Quality on views never trained on",
               f"PSNR {ho['psnr_db_mean']} dB mean (median {ho['psnr_db_median']}), SSIM {ho['ssim_mean']}, on {ho['heldout_frames']} held-out frames",
               "`pipeline/eval_renders.py`" + (f", every {ho['holdout_every']}th frame held out" if ho.get("holdout_every") else ""))
    wp = m.get("web_parts") or {"files": 1, "total": web["value"], "max_bytes": web["bytes"]}
    where = "`viewer/assets/scene.spz`" + (f" and {wp['files'] - 1} more part{'s' if wp['files'] > 2 else ''} streamed after it" if wp["files"] > 1 else "")
    same = wp["total"] == hi["value"]
    text = row(text, "Model", (f"{hi['value'] / 1e6:.2f} million splats, the same model on the laptop and on the web " if same else
                               f"{hi['value'] / 1e6:.2f} million splats on the laptop; {wp['total'] / 1e6:.2f} million in the web copy ")
               + f"({where}, each under {wp['max_bytes'] / 2**20 + 0.5:.0f} MiB)", "splat counts read from the `.spz` headers")
    text = row(text, "Walkable floor", f"{nav['navigable_m2']} m², floor heights from {nav['floor_min_m']:.2f} m to {nav['floor_max_m']:.2f} m "
               "(stage and stepped aisles)", "`viewer/assets/nav.json` stats, built with `--levels`")
    text = row(text, "Places", f"{places['total']} places in {places['zones']} zones, "
               + ("every one with a walkable standing spot" if places["withWalkableApproach"] == places["total"]
                  else f"{places['withWalkableApproach']} with a walkable standing spot"), "`scripts/nav_eval.mjs`")
    text = row(text, "Routes found", f"{routes['found']:,} of {routes['pairsTried']:,} (every ordered pair), "
               f"{routes['samplesOutsideWalkableArea']} route points outside the walkable floor",
               f"same; median detour {routes['detourFactor_median']:.2f}, median planning {routes['planTime_ms_median']:.1f} ms")
    text = row(text, "Scale", f"{len(scale['strips'])} tape strips of 1.000 m agree within {scale['spread_pct']:.1f} %", "`scripts/scale_from_strips.py`")
    text = re.sub(r"The web model is about \d+ MB[^,]*", f"The web model is about {wp['max_bytes'] / 1e6:.0f} MB"
                  + (f" (then {wp['files'] - 1} more parts load in the background)" if wp["files"] > 1 else ""), text)
    if m["doors"] == "shut-swing":
        code = ["pipeline/people_masks.py", "pipeline/closed_door_masks.py", "pipeline/split_door_leaves.py", "viewer/src/app/doors.js"]
        words = ("people outlined in frames and left out of training; the back doors are trained shut and only the space a "
                 "moving leaf swept is masked; each leaf is cut into its own file and swings open as the visitor walks up")
        if m.get("zone_clean") and tracked("pipeline/zone_clean.py"):
            code.append("pipeline/zone_clean.py")
            words += "; floaters cleaned per zone (white walls, glass, shiny floor, seats each with their own filters)"
        text = row(text, "People and doors", words, ", ".join(f"`{c}`" for c in code))
    README.write_text(text, encoding="utf-8")
    print(f"{README.relative_to(ROOT)}: numbers of {m['model']}")


if __name__ == "__main__":
    main()
