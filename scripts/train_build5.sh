#!/usr/bin/env bash
# Build 5: build 3 (scene_24000, better than build 4 on held-out views) trained on with blur-filtered frames, the 17 Dec reference clips (seats, doors from the lobby side,
# stage lights) and doors trained closed. Started from build 3 (data/venue3/build5/ds/init.ply). Growth is short and gentle: restarted growth in build 4 added many faint splats and lost 1.4 dB.
# Usage: bash scripts/train_build5.sh [steps]      (default 10000; held-out split identical to build 3: every 20th image)
set -e
STEPS="${1:-10000}"
DS=data/venue3/build5/ds; OUT=data/venue3/build5/out
mkdir -p "$OUT"
test -f "$DS/init.ply" && test -d "$DS/sparse/0" && test -d "$DS/images"
# Door masks: the doors agent's override (closed views unmasked, open/moving-leaf views masked) replaces build 3's.
if [ -d data/venue3/build5/door_masks_override ]; then
  # rm first: ds masks may be hard links to build 3's, and cp over a hard link would change build 3 too
  for m in data/venue3/build5/door_masks_override/*.png; do
    [ -e "$m" ] || continue; rm -f "$DS/masks/$(basename "$m")"; cp "$m" "$DS/masks/"
  done
fi
.venv/Scripts/python.exe pipeline/full_speed.py tools/brush/app/brush_app.exe "$DS" \
  --total-steps "$STEPS" --max-splats 5200000 --max-resolution 1920 --sh-degree 0 \
  --lr-mean 1e-5 --growth-stop-iter $((STEPS * 3 / 10)) \
  --export-path "$OUT" --export-name "scene_{iter}.ply" --export-every 2000 \
  --eval-split-every 20 --eval-every "$STEPS" --eval-save-to-disk 2>&1 | grep -av "select=" > data/venue3/build5/train.log
