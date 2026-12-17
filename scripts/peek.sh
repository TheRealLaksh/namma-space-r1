#!/usr/bin/env bash
# Quick look at a training export with the map and places of a finished stage (same cameras, so the same coordinates).
# Usage: bash scripts/peek.sh <scene.ply> <finished stage> <out stage> <site folder>
set -e
P=.venv/Scripts/python.exe; mkdir -p "$3"
$P pipeline/clean_splat.py "$1" "$3/clean.ply" --min-opacity 0.01 --max-count 5000000 --lo 0.7 --pad 0.1
$P pipeline/open_doors.py "$3/clean.ply" docs/leaves_venue3.json data/venue3/joined3/final "$3/open.ply" --thick 0.36 --inset 0.12 | grep cleared
$P pipeline/remove_floaters.py "$3/open.ply" "$2/config.json" data/venue3/build2/ds/sparse/0 "$3/final.ply" --levels --keep-structure --path-radius 0.28 > /dev/null
node pipeline/ply_to_spz.mjs "$3/final.ply" "$3/scene.spz"
cp "$2/config.json" "$2/nav.json" "$2/pois.json" "$3/"
bash scripts/local_site.sh "$3" "$4"
