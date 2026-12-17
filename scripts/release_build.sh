#!/usr/bin/env bash
# One trained build -> laptop stage, 3-part web stage, deploy folder (app at /app/, landing at /), local browser tests.
# Uploads nothing. Usage: bash scripts/release_build.sh <scene.ply> <prefix, e.g. data/venue3/stage9> [AR commit to pin]
# The phone AR is pinned to the commit given (default df5d99f, live since 19:50) so unapproved AR work in viewer/ stays
# out; Laksh decides when a newer AR goes live.
set -euo pipefail
cd "$(dirname "$0")/.."
PLY=$1; PRE=$2; AR=${3:-df5d99f}; P=.venv/Scripts/python.exe
ZONE_CLEAN=1 bash scripts/stage_quick.sh "$PLY" "$PRE" --leaves
W3="${PRE}w3"; rm -rf "$W3"; mkdir -p "$W3"
$P pipeline/clean_splat.py "${PRE}hi/final.ply" "$W3/all.ply" --min-opacity 0.0 --max-count 4350000 --lo 0 --pad 0.5 --max-scale-frac 10 | tail -1
cp "${PRE}web"/{config.json,nav.json,pois.json,doors.json,door_a_leaf.spz,door_b_leaf.spz} "$W3/"
$P pipeline/web_parts.py "$W3/all.ply" "$W3"
for n in scene scene_part1 scene_part2; do node pipeline/ply_to_spz.mjs "$W3/$n.ply" "$W3/$n.spz"; rm "$W3/$n.ply"; done
rm "$W3/all.ply"
$P scripts/stage_deploy.py namma-space-finals "$W3"
D=deploy/namma-space-finals
git show "$AR:viewer/ar.html" > "$D/ar.html"
rm -rf "$D/src/ar"; mkdir -p "$D/src/ar"
for f in $(git ls-tree --name-only "$AR" viewer/src/ar/); do git show "$AR:$f" > "$D/src/ar/$(basename "$f")"; done
git show "$AR:viewer/src/nav/planner.js" > "$D/src/nav/planner.js"
bash scripts/stage_landing.sh root "$D" deploy/namma-space-finals-landing
echo "ready: deploy/namma-space-finals-landing (app at /app/), web model $W3, laptop ${PRE}hi"
