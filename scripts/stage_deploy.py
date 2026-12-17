"""Copy the viewer into deploy/<name> (static files only), ready for Cloudflare Pages (or any static host).

Usage: python scripts/stage_deploy.py [name] [assets folder]        default: namma-space-r2, viewer/assets
With an assets folder only its scene.spz, config.json, nav.json and pois.json are taken (a model staged outside viewer/assets).
Then deploy with scripts/deploy_cloudflare.ps1 (Cloudflare Pages, free plan, commercial use allowed) and run
`node scripts/check_live.mjs https://<project>.pages.dev` before putting the link in any submission.
Cloudflare Pages allows files up to 25 MiB: the staging step stops if the model is bigger (retrain with fewer splats or raise
the opacity cut in clean_splat.py).
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
name = sys.argv[1] if len(sys.argv) > 1 else "namma-space-r2"
dst = ROOT / "deploy" / name
shutil.rmtree(dst, ignore_errors=True)
dst.mkdir(parents=True)
src = ROOT / "viewer"
for item in ("index.html", "ar.html", "styles.css", "src", "vendor"):
    (shutil.copytree if (src / item).is_dir() else shutil.copy2)(src / item, dst / item)
assets = dst / "assets"
assets.mkdir()
model = Path(sys.argv[2]) if len(sys.argv) > 2 else src / "assets"
wanted = ({"scene.spz", "config.json", "nav.json", "pois.json", "door_a_leaf.spz", "door_b_leaf.spz", "doors.json"}
          if len(sys.argv) > 2 else None)                # door leaves only exist in stages made with stage_quick.sh --leaves
for f in model.iterdir():
    if wanted is not None and f.name not in wanted and not (f.name.startswith("scene_part") and f.suffix == ".spz"):
        continue
    if f.suffix != ".ply":                         # the raw .ply is large and the viewer ships the .spz
        shutil.copy2(f, assets / f.name)
(dst / "_headers").write_text("/assets/*\n  Cache-Control: public, max-age=300\n")        # Cloudflare Pages header rules
too_big = [p for p in dst.rglob("*") if p.is_file() and p.stat().st_size > 25 * 1024 * 1024]
if too_big:
    sys.exit("Cloudflare Pages allows files up to 25 MiB; too big: " + ", ".join(f"{p.name} ({p.stat().st_size / 1048576:.1f} MiB)" for p in too_big))
files = sum(1 for p in dst.rglob("*") if p.is_file())
size = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file()) / 1e6
print(f"staged {files} files, {size:.1f} MB in {dst}")
