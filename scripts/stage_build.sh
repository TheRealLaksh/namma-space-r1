#!/usr/bin/env bash
# From a trained model to two ready viewers (laptop: every splat; web: under Cloudflare's 25 MB), for the finals venue.
# Usage: bash scripts/stage_build.sh <build folder> <scene.ply> <solved sparse> <stage prefix>
# e.g.   bash scripts/stage_build.sh data/venue3/build2 data/venue3/build2/out/scene_36000.ply data/venue3/joined3/final data/venue3/stage2
set -e
B=$1; PLY=$2; SOLVED=$3; OUT=$4; P=.venv/Scripts/python.exe; F="$P pipeline/full_speed.py $P"; SP=$B/ds/sparse/0
mkdir -p "$OUT" "${OUT}hi"
H=${OUT}hi
$F pipeline/clean_splat.py "$PLY" "$H/clean.ply" --min-opacity 0.01 --max-count 4000000 --lo 0.7 --pad 0.1
$F pipeline/open_doors.py "$H/clean.ply" docs/leaves_venue3.json "$SOLVED" "$H/open.ply" --thick 0.36 --inset 0.12 | grep cleared
$F pipeline/make_config.py "$SP" "$H/open.ply" "$H/config.json" --turn 180 --max-wall-correction 4 > /dev/null
$F scripts/scale_from_strips.py docs/strips_venue3.json "$SOLVED" data/venue3/images --report "$H/scale.json" | tail -1
FACTOR=$($P -c "import json;print(json.load(open('$H/scale.json'))['metres_per_unit']/json.load(open('$H/config.json'))['scale'])")
echo "scale factor from the tape strips: $FACTOR"
$F pipeline/rescale_config.py "$H/config.json" "$FACTOR"
$F pipeline/remove_floaters.py "$H/open.ply" "$H/config.json" "$SP" "$H/final.ply" --levels --keep-structure --path-radius 0.28 --report "$H/floaters.json" > /dev/null
$F pipeline/view_settings.py "$H/config.json" "$SP" "$H/final.ply" --levels --start-frame frame_01717.jpg
$F pipeline/build_navgrid.py "$H/final.ply" "$H/config.json" "$H/nav.json" --sparse "$SP" --report "$H/nav_report.json" --png "$H/navgrid.png" --levels | grep -E "navigable_m2|floor between|observed|WARN" || true
$F scripts/pois_from_frames.py docs/places_venue3.json "$SP" "$H/config.json" "$H/pois.json" | grep -E "NOT|written" || true
$F scripts/finish_venue3.py "$H/pois.json" "$H/final.ply" "$H/config.json" "$H/nav.json"
node pipeline/ply_to_spz.mjs "$H/final.ply" "$H/scene.spz"
$F pipeline/clean_splat.py "$H/final.ply" "$OUT/final.ply" --min-opacity 0.04 --max-count 1430000 --lo 0.1 --pad 0.5
node pipeline/ply_to_spz.mjs "$OUT/final.ply" "$OUT/scene.spz"
cp "$H/config.json" "$H/nav.json" "$H/pois.json" "$OUT/"
node scripts/nav_eval.mjs "$H/nav.json" "$H/pois.json" "$H/nav_eval.json" | grep -E "pairsTried|\"found|outside|successRate|navigable"
ls -la "$OUT/scene.spz" "$H/scene.spz"
