#!/usr/bin/env bash
# Every picture and number of the pitch from one build: slides, script PDF and the offline demo site.
# Usage: bash scripts/pitch_refresh.sh <build folder> <eval folder> <stage prefix> <out.pdf>
# SITE=<folder> renders from that folder instead of demo/site (SITE_COPY=demo/site copies a staged site there as it is,
# door leaves included, instead of building it from viewer/ and the stage), so demo/site is left alone.
set -e
B=$1; EVAL=$2; STAGE=$3; PDF=$4; P=.venv/Scripts/python.exe; W=data/venue3/pitch; BASE=http://localhost:8095/
mkdir -p $W demo/present/img demo/script/shots
SITE=${SITE:-demo/site}
if [ -n "${SITE_COPY:-}" ]; then mkdir -p "$SITE"; cp -r "$SITE_COPY"/. "$SITE"/; else bash scripts/local_site.sh "${STAGE}hi" "$SITE"; fi
$P -m http.server 8095 --bind 127.0.0.1 --directory "$SITE" > /dev/null 2>&1 &
SERVER=$!
trap 'kill $SERVER' EXIT
sleep 2
$P scripts/pitch_facts.py "$B/eval_report.json" "${STAGE}hi"
node scripts/pitch_stills.mjs $BASE $W
ffmpeg -v error -y -i $W/hero.png -q:v 2 demo/present/img/hero.jpg
cp $W/walkmap.png demo/present/img/walkmap.png
$P scripts/pitch_matches.py "$EVAL" "$B/ds/images" data/venue3/frame_times.json demo/present/img R01:155 R01:364 R05:409 R05:217
cp -r demo/present "$SITE"/
node test/e2e/finals.e2e.mjs $BASE $W/shots
node scripts/pitch_slides.mjs $W/slides $BASE
cp $W/slides/s?.jpg demo/script/shots/
for k in 1 2 3 4 5 6; do cp $W/shots/d$k.jpg demo/script/shots/; done
node demo/script/make_script.mjs "$PDF"
