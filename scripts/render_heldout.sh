#!/usr/bin/env bash
# Renders the held-out views (every 20th frame) of <ds folder>/init.ply with Brush at (almost) zero learning rate: one step,
# so the splats are not changed. Usage: bash scripts/render_heldout.sh <ds folder> <out folder>
# <ds folder> holds init.ply plus images, masks and sparse (junctions to the training dataset); renders land in <out>/eval_1.
set -e
cd /c/dev/namma-space
L=1e-12
.venv/Scripts/python.exe pipeline/full_speed.py tools/brush/app/brush_app.exe "$1" --total-steps 1 --lr-mean $L --lr-mean-end $L \
  --mean-noise-weight 0 --lr-coeffs-dc $L --lr-opac $L --lr-scale $L --lr-scale-end $L --lr-rotation $L --refine-every 100000 \
  --growth-stop-iter 0 --max-resolution 1280 --sh-degree 3 --eval-split-every 20 --eval-every 1 --eval-save-to-disk \
  --export-every 100000 --export-path "$2" --export-name x.ply
