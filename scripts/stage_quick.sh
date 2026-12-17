#!/usr/bin/env bash
# Stages a training export with the cameras, map and places of build 2 (same cameras), the Door A/B patch, a laptop copy
# and a web copy under Cloudflare's 25 MiB file limit.
# Usage: [ZONE_CLEAN=1] bash scripts/stage_quick.sh <scene.ply> <out prefix>     e.g. data/venue3/build4/out/scene_28000.ply data/venue3/stage4
#        bash scripts/stage_quick.sh <scene.ply> <out prefix> --leaves
# --leaves (build 5 on: doors trained shut with pipeline/closed_door_masks.py): no door clearing and no open-door patch;
# the moving leaf of Door A and B is cut out before the floater pass (pipeline/split_door_leaves.py) into
# door_a_leaf.spz / door_b_leaf.spz + doors.json next to scene.spz, and the viewer swings them open (viewer/src/app/doors.js).
set -e
P=.venv/Scripts/python.exe; F="$P pipeline/full_speed.py"; HI="$2hi"; WEB="$2web"; mkdir -p "$HI" "$WEB"
$F $P pipeline/clean_splat.py "$1" "$HI/clean.ply" --min-opacity 0.01 --max-count 5500000 --lo 0.7 --pad 0.1
if [ "$3" = "--leaves" ]; then
$F $P pipeline/split_door_leaves.py "$HI/clean.ply" docs/doors_venue3.json "$HI/leaves"
$F $P pipeline/remove_floaters.py "$HI/leaves/scene.ply" data/venue3/stage2hi/config.json data/venue3/build2/ds/sparse/0 "$HI/final.ply" --levels --keep-structure --path-radius 0.28 > /dev/null
for L in door_a_leaf door_b_leaf; do $F node pipeline/ply_to_spz.mjs "$HI/leaves/$L.ply" "$HI/$L.spz"; cp "$HI/$L.spz" "$WEB/"; done
cp "$HI/leaves/doors.json" "$HI/"; cp "$HI/leaves/doors.json" "$WEB/"
else
$F $P pipeline/open_doors.py "$HI/clean.ply" docs/leaves_venue3.json data/venue3/joined3/final "$HI/open.ply" --thick 0.36 --inset 0.12 | grep cleared
$F $P pipeline/remove_floaters.py "$HI/open.ply" data/venue3/stage2hi/config.json data/venue3/build2/ds/sparse/0 "$HI/nofl.ply" --levels --keep-structure --path-radius 0.28 > /dev/null
$F $P pipeline/door_patch.py apply "$HI/nofl.ply" docs/doors_venue3.json data/venue3/doors/t2000/door_patch.ply "$HI/final.ply"
fi
if [ "${ZONE_CLEAN:-0}" = 1 ]; then   # opt-in: a different clean-up for each part of the venue (docs/zones_venue3_clean.json)
$F $P pipeline/zone_clean.py "$HI/final.ply" docs/zones_venue3_clean.json data/venue3/stage2hi/config.json data/venue3/build3/ds/sparse/0 "$HI/zoned.ply" --nav data/venue3/stage2hi/nav.json --report "$HI/zone_clean.json" | tail -1
mv "$HI/zoned.ply" "$HI/final.ply"
fi
$F node pipeline/ply_to_spz.mjs "$HI/final.ply" "$HI/scene.spz"
$F $P pipeline/clean_splat.py "$HI/final.ply" "$WEB/final.ply" --min-opacity 0.0 --max-count 1450000 --lo 0 --pad 0.5 --max-scale-frac 10
$F node pipeline/ply_to_spz.mjs "$WEB/final.ply" "$WEB/scene.spz"
cp data/venue3/stage2hi/config.json data/venue3/stage2hi/nav.json data/venue3/stage2hi/pois.json data/venue3/stage2hi/nav_eval.json "$HI/"
cp data/venue3/stage2/config.json data/venue3/stage2/nav.json data/venue3/stage2/pois.json "$WEB/"
if [ "$3" = "--leaves" ]; then for D in "$HI" "$WEB"; do $P -c "import json,sys; p=sys.argv[1]; c=json.load(open(p)); c['doors']='assets/doors.json'; json.dump(c,open(p,'w'),indent=2)" "$D/config.json"; done; fi
ls -la "$HI/scene.spz" "$WEB/scene.spz"
