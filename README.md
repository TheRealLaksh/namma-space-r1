<div align="center">

# Parallax

**Team Claudus**

**One phone video in. A walkable, searchable 3D twin out.**

Namma Space, Techfest IIT Bombay 2026 (sponsored by Juspay) · Finals

<a href="https://namma-space-finals.pages.dev/app/"><img alt="Open the live app" src="https://img.shields.io/badge/live_app-open_it-f97316?style=for-the-badge&labelColor=111111"></a>

<b><a href="https://namma-space-finals.pages.dev/app/">namma-space-finals.pages.dev/app</a></b> · phone AR: <b><a href="https://namma-space-finals.pages.dev/app/ar.html">/app/ar.html</a></b> · start page: <b><a href="https://namma-space-finals.pages.dev">namma-space-finals.pages.dev</a></b><br>
<sub>Desktop browser with WebGL 2. The web model is about 24 MB (then 3 more parts load in the background), so the first load takes a moment.</sub>

</div>

This branch is the finals version: the same pipeline as Round 2, extended for a large venue with steps, a stage and two
floors joined by doors, plus a guided tour and a phone AR guide. The Round 2 version stays on the
[`round-2`](https://github.com/TheRealLaksh/namma-space-r1/tree/round-2) branch.

## The finals venue

New SAC, third floor, IIT Bombay: the hall (one stepped seat block, two stepped side aisles, a raised stage, two back doors)
and the lobby, landings and corridor outside it. Each back door opens to a landing that steps down to the lobby, so hall
and lobby form one loop. Filmed by team Claudus on 16 December 2026: five clips, 39 min 46 s in all, on an iPhone held on a
DJI gimbal, 4K at 30 frames per second. Five short reference clips (seats, stage lights, a door from the lobby side) were
filmed on 17 December. Every strip of blue tape on the floor is exactly 1 m long and sets the scale.

<!-- REFRESH AFTER BUILD 5: every number in this table (see submission/finals/REFRESH_AFTER_BUILD5.md in the private repo) -->
| Measure | Result | Source |
|---|---|---|
| Quality on views never trained on | PSNR 26.64 dB mean (median 26.97), SSIM 0.889, on 181 held-out frames | `pipeline/eval_renders.py`, every 20th frame held out |
| Model | 5.08 million splats, the same model on the laptop and on the web (`viewer/assets/scene.spz` and 3 more parts streamed after it, each under 23 MiB) | splat counts read from the `.spz` headers |
| Walkable floor | 195.6 m², floor heights from -0.20 m to 1.06 m (stage and stepped aisles) | `viewer/assets/nav.json` stats, built with `--levels` |
| Places | 38 places in 7 zones, every one with a walkable standing spot | `scripts/nav_eval.mjs` |
| Routes found | 1,406 of 1,406 (every ordered pair), 0 route points outside the walkable floor | same; median detour 1.12, median planning 5.7 ms |
| Scale | 3 tape strips of 1.000 m agree within 2.4 % | `scripts/scale_from_strips.py` |

## What is new since Round 2

| Area | What it does | Code |
|---|---|---|
| Floors at different heights | `--levels`: cameras on the stage and upper rows are kept, the raised floor stays walkable, every map cell has a floor height, edges taller than 0.28 m are blocked; eyes, route line and map follow the floor | `pipeline/floor_levels.py`, `pipeline/build_navgrid.py`, `viewer/src/nav/grid.js` |
| Long captures | frames picked by camera movement across several clips | `pipeline/select_frames.py`, `pipeline/sharper_set.py` |
| Joining spaces | hall and lobby solved apart and joined through the frames filmed in the doorways; strays dropped, single frames placed again | `pipeline/join_spaces.py`, `pipeline/drop_strays.py`, `pipeline/place_again.py`, `pipeline/densify.py` |
| People and doors | people outlined in frames and left out of training; the back doors are trained shut and only the space a moving leaf swept is masked; each leaf is cut into its own file and swings open as the visitor walks up; floaters cleaned per zone (white walls, glass, shiny floor, seats each with their own filters) | `pipeline/people_masks.py`, `pipeline/closed_door_masks.py`, `pipeline/split_door_leaves.py`, `viewer/src/app/doors.js`, `pipeline/zone_clean.py` |
| Scale | metres from the 1 m tape strips, triangulated in several frames | `scripts/scale_from_strips.py` |
| Seat rows and rooms | every measured seat row, rooms and tour stops | `scripts/finish_venue3.py`, `docs/places_venue3.json` |
| Guided tour | button, key `P` or `?tour=1` | `viewer/src/app/tour.js`, `viewer/src/ui/tour-bar.js` |
| Phone AR | route ribbon over the live camera; motion sensors count steps and turns; one look at a known place lines the map up | `viewer/ar.html`, `viewer/src/ar/` |
| Walking | eases in and out, glides along walls, finds the short way round a door frame | `viewer/src/app/walker.js` |

## Try it

```
npm run serve          # then open http://localhost:8088/?autostart=1
```
`?to=stage` starts a route, `?tour=1` the guided tour, `ar.html` the phone guide (needs https on a phone). Controls are as
in Round 2: `W` `A` `S` `D` to walk, drag to look, `/` to search, `M` minimap, `?` help.

## Run the pipeline on the finals capture

Tools and setup as in Round 2 (Python 3.11, Node 22, FFmpeg, COLMAP 4.2.1, Brush 0.3.0; see the `round-2` README).
```
python pipeline/select_frames.py data/venue3_clips data/venue3 --target 2600
pipeline/run_colmap_gpu.ps1 data/venue3 -Overlap 12 -Mapper global_mapper -FocalPx 1160 -Levels
# train with Brush on the solved cameras, then clean, scale, floaters, first view, walkable grid and places:
bash scripts/stage_build.sh <build folder> <scene.ply> <solved sparse> <stage prefix>
bash scripts/local_site.sh <stage prefix>hi site     # a local copy of the app with that model
```
`pipeline/people_masks.py` needs PyTorch (not in `requirements.txt`); run it in a separate environment that has it.

## Tests

```
npm test
python -m unittest discover -s test -p "test_*.py"
```

## Our work, and open source

**Written by us:** everything in `pipeline/`, `scripts/`, `test/`, `viewer/src/` (with `viewer/index.html`, `viewer/ar.html`
and `viewer/styles.css`). Our code is MIT licensed (`LICENSE`).

**Data:** our own video of the venue, filmed by team Claudus on 16 and 17 December 2026. No public dataset, third-party
capture, pre-trained scene or AI-generated model is used. No paid API is used.

| Used as is | Version | Used for | Licence (all allow commercial use under their terms) |
|---|---|---|---|
| [COLMAP / pycolmap](https://github.com/colmap/colmap) | 4.2.1 | structure from motion (global mapper) | BSD-3-Clause |
| [Brush](https://github.com/ArthurBrussee/brush) | 0.3.0 | Gaussian splat training | Apache-2.0 |
| [Spark](https://github.com/sparkjsdev/spark), in `viewer/vendor/` | 2.4.0 | splat rendering, ray picking, `.spz` writing | MIT, © World Labs Technologies, Inc. |
| [three.js](https://github.com/mrdoob/three.js), in `viewer/vendor/` | r180 | 3D scene, camera, AR overlay | MIT, © three.js authors |
| [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) | ResNet-50 weights | outlines of people in frames, kept out of training | GPL-3.0 |
| [PyTorch](https://pytorch.org) | as installed | runs Robust Video Matting | BSD-3-Clause |
| [FFmpeg](https://ffmpeg.org) | 9.0 full build | video decoding | GPL-3.0 (this build) |
| [OpenCV](https://opencv.org) (opencv-python-headless) | 5.0.0.93 | image operations | Apache-2.0 |
| [NumPy](https://numpy.org) | 2.4.6 | array maths | BSD-3-Clause |
| [plyfile](https://github.com/dranjan/python-plyfile) | 1.1.5 | splat file reading and writing (command-line tools only) | GPL-3.0 |
| [Playwright](https://github.com/microsoft/playwright) | 1.64.1 | packing step, browser tests, screen recording | Apache-2.0 |
| [DJI Mimo](https://www.dji.com/mimo) | phone app | filming with the gimbal | DJI end user licence |
| [Cloudflare Pages](https://pages.cloudflare.com) | free plan | hosting the static app | Cloudflare terms of service |

The interface icons are our own drawings in the style of [Phosphor Icons](https://phosphoricons.com) (MIT).

## Rounds

| Branch | What is in it |
|---|---|
| [`round-1`](https://github.com/TheRealLaksh/namma-space-r1/tree/round-1) | Round 1: the free-roaming 3D model and web viewer |
| [`round-2`](https://github.com/TheRealLaksh/namma-space-r1/tree/round-2) | Round 2: places, search and navigation in our own space |
| [`finals`](https://github.com/TheRealLaksh/namma-space-r1/tree/finals) | Finals (this branch): the New SAC hall and lobby, floors at different heights, tour and phone AR |
