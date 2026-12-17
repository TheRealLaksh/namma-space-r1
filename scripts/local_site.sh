#!/usr/bin/env bash
# Builds a local test site from the viewer code and one staged model, without touching viewer/assets (the Round 2 files).
# Usage: bash scripts/local_site.sh data/venue3/stage1 data/venue3/site
set -e
mkdir -p "$2/assets"
cp -r viewer/index.html viewer/ar.html viewer/styles.css viewer/src viewer/vendor "$2/"
[ -d demo/present ] && cp -r demo/present "$2/"
for f in scene.spz config.json nav.json pois.json; do cp "$1/$f" "$2/assets/$f"; done
for f in "$1"/*_leaf.spz "$1"/scene_part*.spz "$1/doors.json"; do if [ -f "$f" ]; then cp "$f" "$2/assets/"; fi; done   # door leaves (stage_quick.sh --leaves)
echo "site in $2"
