"""Writes demo/landing/facts.js (window.PARALLAX) from the project's own facts files, so the landing page never holds a
number of its own. Run it again whenever the model changes (after docs/finals_facts.py has rewritten finals_model.json).

Sources: docs/finals_model.json (every model number, written by docs/finals_facts.py from the model's files),
docs/team.json, docs/finals_abstract_facts.json (words, links, SOP, features), data/venue3/scale3.json (tape strips),
ffprobe of data/venue3_clips (filmed minutes), docs/README_finals.md (credits table), the web stage's pois.json
(zone outlines and places drawn on the point cloud). The held-out real/render pair is copied into demo/landing/media.

Usage: .venv/Scripts/python.exe scripts/landing_facts.py [--pois data/venue3/site5w/assets/pois.json]
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo/landing"
# real capture frames and app screenshots shown on the page (copied at web size; all our own)
STATIC = [
    ("data/venue3/images/frame_00700.jpg", "media/frame_seats.jpg"),     # seat block and both stepped aisles
    ("data/venue3/images/frame_00401.jpg", "media/frame_door.jpg"),      # Door A shut, with a 1 m strip
    ("data/venue3/images/frame_01007.jpg", "media/frame_strip.jpg"),     # 1 m strip on the hall carpet
    ("demo/script/shots/d3.jpg", "media/app_route.jpg"),                 # route lobby -> stage (finals e2e test)
    ("demo/script/shots/d2.jpg", "media/app_search.jpg"),                # search results for 'washroom'
    ("demo/script/shots/d4.jpg", "media/app_card.jpg"),                  # hall from the stage, place card
    ("demo/ui-shots/6-bigmap.jpg", "media/app_map.jpg"),                 # large floor plan with a running route
    ("demo/ui-shots/9-tour.jpg", "media/app_tour.jpg"),                  # guided tour caption
]
AR_DEMO = "submission/finals/TM-60628EED289_Claudus/ar_demo/Parallax_AR_demo_TM-60628EED289.mp4"
NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def read(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def credits_table():
    """The 'Used as is' table of README_finals.md, as rows of name, url, version, use, licence."""
    rows, on = [], False
    for line in (ROOT / "docs/README_finals.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("| Used as is"):
            on = True
            continue
        if on and line.startswith("|---"):
            continue
        if on and not line.startswith("|"):
            break
        if on:
            cells = [c.strip() for c in line.strip("|").split("|")]
            m = re.match(r"\[(.+?)\]\((.+?)\)(.*)", cells[0])
            name, url = (m.group(1), m.group(2)) if m else (cells[0], None)
            rows.append({"name": name, "url": url, "version": cells[1], "use": cells[2],
                         "licence": re.sub(r"`", "", cells[3])})
    return rows


def picture(src, dst, width=1400):
    """A web-size JPEG of a real frame or a render (ffmpeg, so no Python imaging library is needed)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ROOT / src), "-vf", f"scale={width}:-2", "-q:v", "4", str(dst)],
                   check=True)
    return dst.relative_to(OUT).as_posix()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pois", default="data/venue3/site5w/assets/pois.json")
    a = ap.parse_args()

    model, team, words = read("docs/finals_model.json"), read("docs/team.json"), read("docs/finals_abstract_facts.json")
    scale = read("data/venue3/scale3.json")
    pois = read(a.pois)
    final = ROOT / "data/venue3/build5/FINAL.json"
    if final.exists() and final.stat().st_mtime > (ROOT / "docs/finals_model.json").stat().st_mtime:
        print("warning: build5/FINAL.json is newer than docs/finals_model.json; run docs/finals_facts.py first", file=sys.stderr)

    walks = sorted((ROOT / "data/venue3_clips").glob("R0[1-5]_*"))
    later = sorted((ROOT / "data/venue3_clips").glob("R[01][0-9]_*"))
    later = [p for p in later if p not in walks and p.name[:3] > "R05"]
    seconds = round(sum(capture_log.probe(p)["seconds"] for p in walks))

    examples = []
    for ex in model["examples"]:
        examples.append({**{k: ex[k] for k in ("kind", "frame", "psnr_db", "clip", "second")},
                         "real": picture(ex["real"], OUT / f"media/{ex['kind']}_real.jpg"),
                         "render": picture(ex["render"], OUT / f"media/{ex['kind']}_render.jpg")})

    for src, dst in STATIC:
        picture(src, OUT / dst, 1280)
    ar_src, ar_out = ROOT / AR_DEMO, OUT / "media/ar.mp4"
    if ar_src.exists() and not ar_out.exists():  # the phone part of the AR demo, 14 s (mp4 files are not committed)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "6", "-t", "14", "-i", str(ar_src), "-vf",
                        "crop=480:1010:690:35,scale=360:-2,format=yuv420p", "-c:v", "libx264", "-crf", "28", "-preset", "slow",
                        "-an", "-movflags", "+faststart", str(ar_out)], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "4", "-i", str(ar_out), "-frames:v", "1", "-q:v", "3",
                        str(OUT / "media/ar.jpg")], check=True)

    n, ev, h, cams = model["nav"], model["nav_eval"], model["heldout"], model["cameras"]
    pairs = [[p.replace("{seat_walked}", str(n["seat_gaps"]["walked"])).replace("{seat_gaps}", str(n["seat_gaps"]["gaps"]))
              for p in pair] for pair in words["what_failed_pairs"]]
    doors = model.get("doors") or "patch"
    facts = {
        "note": "Written by scripts/landing_facts.py from the project's facts files; do not edit by hand.",
        "written": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "model": model["model"],
        "team": {"name": team["team_name"], "id": team["team_id"],
                 "members": [{k: m[k] for k in ("name", "college", "current_year", "programme", "role", "team_lead")}
                             for m in team["members"]]},
        "venue": words["venue"]["value"], "venueParts": words["venue"]["parts"], "dek": words["dek"],
        "links": {"app": words["viewer_url"], "ar": words["ar_url"], "deck": words["deck_url"],
                  "repo": words["repo_url"], "branch": words["repo_branch"], "commit": words["repo_commit"]},
        "numbers": {
            "psnr": h["psnr_db_mean"], "psnrMedian": h["psnr_db_median"], "ssim": h["ssim_mean"],
            "heldout": h["heldout_frames"], "holdoutEvery": h["holdout_every"],
            "cameras": cams["registered_images"], "points": cams["points"], "reprojPx": cams["reprojection_px"],
            "perClip": cams["per_clip"],
            "splatsLaptop": model["splats_laptop"]["value"], "splatsWeb": model["splats_web"]["value"],
            "webMB": round(model["splats_web"]["bytes"] / 1e6, 1),
            "walkableM2": n["navigable_m2"], "floorMin": n["floor_min_m"], "floorMax": n["floor_max_m"],
            "maxStep": n["max_step_m"], "phoneHeight": n["phone_height_m"],
            "places": ev["places"]["total"], "zones": ev["places"]["zones"],
            "routesFound": ev["routes"]["found"], "routesTried": ev["routes"]["pairsTried"],
            "detourMedian": ev["routes"]["detourFactor_median"], "planMs": ev["routes"]["planTime_ms_median"],
            "walksThrough": model["walk_eval"]["through"], "walksTried": model["walk_eval"]["tried"],
            "strips": len(scale["strips"]), "stripSpread": scale["spread_pct"],
            "clips": len(walks), "clipsWord": NUMBER_WORDS[len(walks)], "filmedS": seconds,
            "filmed": f"{seconds // 60} min {seconds % 60} s", "laterClips": len(later),
        },
        "examples": examples,
        "doors": {"mode": doors, **words["doors_text"][doors]},
        "features": words["features"], "sop": words["sop_steps"], "sopAsFilmed": words["sop_as_filmed"],
        "fixes": pairs, "limits": words["limitations_short"], "own": words["own_short"],
        "credits": credits_table(), "extra": words["extra_components"],
        "zones": [{"name": z["name"], "polygon": z["polygon"]} for z in pois["zones"]],
        "places": [{"name": p["name"], "at": [p["position"][0], p["position"][2]]} for p in pois["pois"]],
        "media": {
            "hero": "recorded by scripts/record_landing_hero.mjs from the build 5 web stage (data/venue3/site5w), guided tour from Door B, no interface",
            "points": "scripts/landing_points.py: 60,000 of the camera solve's points (data/venue3/joined3/final), ceiling above 3 m left out",
            "ar": "cut from submission ar_demo/Parallax_AR_demo_TM-60628EED289.mp4: the real ar.html replayed over a walk filmed in the lobby",
        },
    }
    (OUT / "facts.js").write_text("window.PARALLAX = " + json.dumps(facts, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    print(f"{OUT / 'facts.js'}: model '{facts['model']}', {facts['numbers']['psnr']} dB, "
          f"{facts['numbers']['splatsLaptop']:,} splats, {len(facts['credits'])} credits, {len(examples)} pairs")


if __name__ == "__main__":
    main()
