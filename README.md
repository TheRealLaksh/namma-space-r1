<div align="center">

# Namma Space

**One phone video in. A walkable, searchable 3D twin out.**

Team Claudus · Round 2 · Namma Space, Techfest IIT Bombay 2026 (sponsored by Juspay)

<a href="https://namma-space-claudus.pages.dev"><img alt="Open the live app" src="https://img.shields.io/badge/live_app-open_it-f97316?style=for-the-badge&labelColor=111111"></a>

<b><a href="https://namma-space-claudus.pages.dev">namma-space-claudus.pages.dev</a></b><br>
<sub>Desktop browser with WebGL 2. The model is 23.5 MB, so the first load takes a moment.</sub>

[![tests](https://github.com/TheRealLaksh/namma-space-r1/actions/workflows/test.yml/badge.svg?branch=round-2)](https://github.com/TheRealLaksh/namma-space-r1/actions/workflows/test.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-111111?style=flat-square)
![Node 22](https://img.shields.io/badge/node-22-111111?style=flat-square)
![MIT licence](https://img.shields.io/badge/licence-MIT-111111?style=flat-square)

<a href="https://namma-space-claudus.pages.dev"><img src="docs/figs/demo.webp" width="100%" alt="Searching for the guitar in the live app, following the route on the floor and arriving in Room B"></a>

<sub>Recorded in the live app: search <b>guitar</b>, get a route around the furniture, press <b>Guide me</b>.</sub>

<a href="#try-it-in-one-minute">Try it</a> · <a href="#how-it-works">How it works</a> · <a href="#setup">Setup</a> · <a href="#results">Results</a> · <a href="#our-work-and-open-source">Credits</a>

</div>

| 552 / 552 | 0 | 29.15 dB | 56 fps |
|:---:|:---:|:---:|:---:|
| routes found between our 24 places | route points outside the walkable floor | mean PSNR on views never trained on | live app at 1080p on our laptop (RTX 5050) |

<sub>How each number was measured, including the ones below our own targets, is in <a href="#results">Results</a>.</sub>

## Our space

We filmed our own student suite (a hall with a kitchen counter and two rooms, about 35 m²) in one 5 min 50 s 4K take with an iPhone on a gimbal. The pipeline turns that video into a photorealistic 3D Gaussian-splat model, derives a walkable map from it, and serves a browser app where you can walk with WASD and mouse, search for a place and follow a route that goes around the furniture. No manual 3D modelling: the geometry comes only from the video; we add the names of places and the outlines of rooms.

![Four frames from the raw walkthrough video: the kitchen, a bedroom, a bed from close up and the blue tape marks on the floor](docs/figs/capture_examples.jpg)

<div align="center"><sub>Frames from the raw take. How to film a space the same way: <a href="docs/CAPTURE_SOP_v2.md">capture procedure</a>.</sub></div>

## Try it in one minute

1. Open the [live app](https://namma-space-claudus.pages.dev), click **Enter**, then **Start exploring**.
2. Press `/` and type `closet` (synonym: finds the wardrobes), `guitr` (typo) or `wash basin` (finds the kitchen sink).
3. Pick a result: the route appears on the floor and the minimap. Choose **Guide me**, **Jump there**, or walk it yourself.
4. Click the view, aim at something and press `E` to see what it is called. Click the minimap to travel. Press `G` to see the walkable floor.

<table>
<tr>
<td width="50%"><img src="docs/figs/app_search.jpg" alt="Searching closet finds the wardrobes through a synonym, nearest first, with walking distances"></td>
<td width="50%"><img src="docs/figs/app_route.jpg" alt="A route to the guitar: arrows on the floor, turn-by-turn steps, name tags on places and the minimap"></td>
</tr>
<tr>
<td align="center"><sub><b>Search.</b> "closet" finds the wardrobes, nearest first</sub></td>
<td align="center"><sub><b>Route.</b> floor arrows, turn-by-turn steps, minimap</sub></td>
</tr>
</table>

To run the same app locally, only Python is needed (the model is in the repository):

```powershell
git clone --branch round-2 https://github.com/TheRealLaksh/namma-space-r1.git
cd namma-space-r1
python -m http.server 8088 --directory viewer      # open http://localhost:8088
```

## What is built

| Judging area | What it does | Code |
|---|---|---|
| **Spatial indexing and POI tagging** | 24 named places and 3 rooms, hash-grid point index, "which room is this" raster, tagging from video frames or in the browser | `viewer/src/poi/`, `scripts/pois_from_frames.py` |
| **Pathfinding** | Walkable grid derived from the splat itself, A* with wall comfort cost, string pulling, turn-by-turn steps | `pipeline/build_navgrid.py`, `viewer/src/nav/` |
| **Search and transition** | Synonyms, typo and prefix tolerance, nearest first on ties, guided walk or glide, minimap | `viewer/src/search/`, `viewer/src/app/`, `viewer/src/ui/` |
| **Code and setup** | Small modules, unit and browser tests, one command from video to web app | `test/`, `pipeline/run_all.py` |

## How it works

```mermaid
flowchart TD
  V["Phone video: one gimbal walk"] --> F["1 Frames: extract_frames.py on FFmpeg"]
  F --> P["2 Camera poses: COLMAP + our pose repair and filter"]
  P --> T["3 Gaussian splat: Brush"]
  T --> C["4 Clean: clean_splat.py"]
  C --> G["5 Place and scale: make_config.py, scale_from_floor.py"]
  G --> R["6 Floaters and view: remove_floaters.py, view_settings.py"]
  R --> N["7 Walkable grid: build_navgrid.py"]
  N --> Z["8 Web packing: ply_to_spz.mjs"]
  G --> I["Places: pois_from_frames.py"]
  Z --> A["viewer/assets: scene.spz, config.json, nav.json, pois.json"]
  I --> A
  A --> W["Browser app on Spark and three.js: search, routes, minimap, tagging"]
  classDef ours fill:#ffd7b8,stroke:#b4430f,color:#000
  classDef tool fill:#e3e8ef,stroke:#5b6573,color:#000
  class F,P,C,G,R,N,Z,I,A,W ours
  class T tool
```

Orange: our code (steps 1, 2, 8 and the app are our code around open-source tools). Grey: open-source tool used as is.

| Step | Input to output | Key choices |
|---|---|---|
| 1 Frames | video to 1600 px images | samples 3 times as many frames as needed, keeps the sharpest of each time window, tone maps HDR phone video |
| 2 Poses | images to cameras and sparse points | SIFT, one shared camera with a focal length prior, sequential matching with loop detection (every pair for short captures), global mapper; cameras that are isolated or solved too high are removed, registered again and bundle adjusted |
| 3 Splat | poses to `.ply` | Brush, 30,000 steps, base colour only, every 20th frame held out and scored (`pipeline/eval_renders.py`); a door that stood shut early in the walk and open later is masked out of the early frames (`pipeline/door_masks.py`) |
| 4 Clean | splat to smaller splat | drops faint, oversized and outlying splats; keeps at most 1.4 million for the web |
| 5 Place | arbitrary COLMAP frame to metres, floor at y = 0 | vertical from the wall planes, floor = lowest layer covering a wide area, true scale from floor distances marked on frames |
| 6 Floaters, view | remove ghosts, set the first view | empties 10 cm voxels that camera rays passed through and the space the camera walked through; eye height, first view and background colour from the capture |
| 7 Walkable grid | splat and rays to `nav.json` | see below |
| 8 Packing | `.ply` to `.spz` | Spark's encoder in a headless browser; files copied into `viewer/assets/` |

### Walkable map and routes

A splat has no surfaces to collide with. `pipeline/build_navgrid.py` slices every Gaussian with horizontal planes from 12 cm to 1.6 m (10 cm apart, the idea of [NavGSim](https://arxiv.org/html/2603.15186)) into a 5 cm grid. A cell is occupied when at least 3 slices cover it; the coverage threshold is the one that best separates cells holding structure-from-motion points from cells that camera rays prove empty. Rays and the filmed path mark free floor (the [OctoMap](https://octomap.github.io/) carving idea). Space never observed counts as blocked. A 25 cm body margin is removed, except along the filmed path so that doorways stay open.

<div align="center">
<img src="docs/figs/navgrid.png" width="420" alt="Top view of the walkable grid of the three rooms">
<br>
<sub>Our three rooms from above. Green: walkable. Red: occupied. Grey: free but not walkable, such as the body margin. Black: never observed. Orange dots: the filmed path.</sub>
</div>

`viewer/src/nav/planner.js` plans with 8-connected A* (no corner cutting, mild cost near the edges), straightens the path where there is line of sight and rounds corners only where the rounded line stays walkable. The same grid stops you at walls and furniture when you walk by hand, and the route is planned again as you move.

### Places and search

Places and room outlines live in one file, `viewer/assets/pois.json`, in metres (y up, floor at y = 0):

```json
{ "id": "kitchen-sink", "name": "Kitchen sink", "category": "appliance",
  "aliases": ["wash basin", "tap"], "position": [x, y, z], "seenFrom": [x, z] }
```

For each place the viewer picks a standing spot on walkable floor, on the side it was seen from and not behind a wall. Search (`viewer/src/search/search.js`) covers names, other names, category, room and description, with stemming, synonym groups, prefix and typo tolerance; rooms are destinations too.

## Setup

Windows, Python 3.11.

| Tool | Where to get it | Put it | Needed for |
|---|---|---|---|
| Python 3.11 | https://www.python.org/downloads/ | on PATH | pipeline, local server, Python tests |
| Node.js 22 or newer | https://nodejs.org/en/download | on PATH | JavaScript tests, packing, browser test |
| FFmpeg full build (needs the `zscale` filter; we used 9.0) | https://www.gyan.dev/ffmpeg/builds/ | `ffmpeg` and `ffprobe` on PATH | frames |
| COLMAP 4.2.1, `colmap-x64-windows-cuda.zip` (NVIDIA GPU) | https://github.com/colmap/colmap/releases/tag/4.2.1 | unzip so that `tools\colmap\app\bin\colmap.exe` exists | camera poses |
| Brush 0.3.0, `brush-app-x86_64-pc-windows-msvc.zip` | https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0 | unzip so that `tools\brush\app\brush_app.exe` exists | training |

Run everything from the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1          # if scripts are blocked: Set-ExecutionPolicy -Scope Process RemoteSigned
python -m pip install -r requirements.txt
# Playwright and Chromium, used by the packing step and the browser test
npm install --prefix video --no-save playwright@1.64.1
node video/node_modules/playwright/cli.js install chromium
```

## Run the pipeline (one command)

Put the raw video (or several clips, processed in name order) in `data\raw_capture\`. Ours is 875 MB, so it is in the submission's `raw_capture` folder, not in this repository. These are the settings of the submitted model:

```powershell
python pipeline/run_all.py data/raw_capture data/venue2 --frames 850 --focal-px 1160 --max-splats 2000000 --scale-marks docs/scale_marks.json --doors docs/doors.json --start-frame frame_00360.jpg
```

* The result is copied into `viewer/assets/`, replacing the shipped model, and the reports into `docs/`. Add `--stage data/venue2/stage` to keep the shipped files.
* Finished steps are skipped on a re-run. `--from-step <frames|poses|train|clean|config|floaters|navgrid|pack|stage>` redoes a step and those after it; `--force` redoes all.
* The first run needs internet once: COLMAP downloads its vocabulary tree for loop detection.
* COLMAP and Brush are not bit-for-bit repeatable, so a new run gives slightly different numbers.

**For another space:** `python pipeline/run_all.py path\to\video.mp4 data/my_space --focal-px 1160`, where `--focal-px` is the focal length in pixels of the 1600 px frames (1160 suits our iPhone's main camera in video; leave it out if unknown). `--scale-marks`, `--doors` and `--start-frame` belong to a particular capture: leave them out. Without marks the scale assumes a phone height of 1.4 m; to fix it, open the viewer with `?edit`, press `K`, measure a known length, then rerun with `--scale-factor <factor> --from-step config`. How to film: `docs/CAPTURE_SOP_v2.md`.

## Tag places

**From video frames** (how the shipped places were made): list each place with a frame and a pixel in `docs/places_picks.json`, and the room outlines in `docs/zones.json`. The script lifts each pixel to 3D using the structure-from-motion points around it.

```powershell
python scripts/pois_from_frames.py docs/places_picks.json data/venue2/brush_dataset/sparse/0 viewer/assets/config.json viewer/assets/pois.json --zones docs/zones.json
```

**In the browser:** open `http://localhost:8088/?edit`, aim at a surface, click or press `E`, give it a name, category and other names, and **Save place**. Draw rooms on the minimap or rename the proposed ones. **Download pois.json** and save it as `viewer/assets/pois.json`. For a new space, first replace that file with `{"version":1,"venue":"My space","zones":[],"pois":[]}`.

## Tests

```powershell
npm test                                              # JavaScript unit tests (no packages needed)
python -m unittest discover -s test -p "test_*.py"    # Python unit tests (FFmpeg on PATH)
python test/run_test.py                               # sample data: COLMAP on the CPU, 36 frames of our capture
npm run serve                                         # terminal 1
npm run e2e                                           # terminal 2: real-browser test (needs Playwright, see Setup)
node scripts/nav_eval.mjs viewer/assets/nav.json viewer/assets/pois.json docs/nav_eval.json
```

The sample data is `test/sample_frames/`; the expected output of `test/run_test.py` is in `test/expected/run_test.txt` (36 of 36 frames registered; about 1.5 minutes on our laptop). Set `E2E_HEADLESS=1` to hide the test browser. The last command repeats the navigation measurements below.

## Results

Measured on the submitted capture.

| Measure | Result | How it was measured |
|---|---|---|
| Frames used | 673 of 850 (79.2 %), below the pipeline's own 85 % target | cameras left in the final COLMAP model (`docs/run_report.json`) |
| Quality on unseen views | PSNR 29.15 dB mean (median 29.77, lowest 11.70), SSIM 0.937 | 34 frames never trained on, compared with renders of the trained model before clean-up and packing, leaving out the masked shut-door pixels; SSIM on grey images (`pipeline/eval_renders.py`) |
| Web model | about 1.36 million splats, 23.5 MB `.spz` | splats left after clean-up; size of `viewer/assets/scene.spz` |
| Web load | 15 to 27 s on a first visit, 1 to 5 s on a repeat visit | two runs of the live app (Brave and Chrome), laptop with RTX 5050, home Wi-Fi, 29 November 2026 |
| Frame rate | 56 frames per second | live app in Chrome at 1920 × 1080 on a 60 Hz display, same laptop, turning at three places |
| Size | about 35 m², one floor; 11.88 m² walkable | outlines of the three rooms in the model (`docs/zones.json`); grid report (`docs/nav_report.json`) |
| Floor directly observed | 30.7 % of the walkable area, below the pipeline's own 70 % target | walkable cells that have splats at floor height; the rest is free because the camera walked there or saw across it |
| Scale | 600 mm floor tiles, sized against two 1.000 m tape marks; the five tile distances used agree within 6.4 % | median of the five marks; spread is (largest minus smallest) / median. This is consistency, not an independent accuracy test |
| Independent scale check | six single 0.600 m tile sides in frames not used for the scale: 3.9 % mean, 7.7 % largest difference | `scripts/scale_from_floor.py docs/scale_check_marks.json data/venue2/brush_dataset/sparse/0`; marked by hand, single tiles are sensitive to a few pixels |
| Places | 24 places in 3 rooms, all with a walkable standing spot (farthest 1.99 m: a few are set further back by hand so the thing is in view) | `scripts/nav_eval.mjs` |
| Routes found | 552 of 552 | every ordered pair of the 24 places |
| Route points outside the walkable area | 0 | each point of each route looked up in the grid; the closest comes 5 cm from the edge of that area |
| Detour | median 1.03, 95th percentile 2.24 | route length / straight-line distance |
| Planning time | median under 1 ms | timed in Node on the same laptop (`docs/nav_eval.json`) |
| Agreement with the walked path | median 6 cm apart; planned routes 0.88 times as long | 64 short stretches of the filmed walk, planned between their ends. The walked path is part of the free space, so this checks consistency |
| Processing time | about 69 min: frames 5, poses 36, training 28, all else under 1 | step times on a laptop RTX 5050 (8 GB), `docs/run_report.json`; the pose figure adds up its stages, and the machine was running another solver at the same time |

## Limitations

* Close-ups of plain wooden doors and bare floor tiles could not be placed by structure-from-motion, so those surfaces are softer than the walls.
* The tape marks appear only in frames that could not be placed, so the scale comes from the floor tiles they were used to size; other tiles in the model agree within a few percent.
* The tube lights, the bright window curtains and the glossy floor reflect light that Gaussian splats reproduce only approximately.
* The two room doors were filmed shut and later open. The early shots are masked (`pipeline/door_masks.py`), but the doorways are still the softest part of the model.
* One floor only: stairs and ramps are not handled by the navigation grid.
* The one-command pipeline is written for Windows and an NVIDIA GPU. The viewer is static files and needs a browser with WebGL 2; we tested Chromium-based browsers.

## Controls

| Key | What it does |
|---|---|
| `W` `A` `S` `D` | walk (the up and down arrows too; left and right turn) |
| `Shift` | go faster |
| drag, or click | look around, or capture the mouse (`Esc` frees it) |
| `/` or `Ctrl+K` | search |
| `E` | name what you aim at |
| `M` | minimap |
| `G` | walkable floor |
| `F` | frame rate |
| `?` | help |
| `K`, `C` | measure a length, open calibration (edit mode or `?debug`) |

On a phone, drag the left half to walk and the right half to look. Address options: `?to=<place-id>` opens a route (for example `?to=guitar`), `?edit` tagging mode, `?clean=1` hides the panels.

## Host it

The viewer is the static folder `viewer/`. For Cloudflare Pages: `npx wrangler login`, then `.\scripts\deploy_cloudflare.ps1 -Name <project>` and `node scripts/check_live.mjs https://<project>.pages.dev`.

## Our work, and open source

**Written by us:** everything in `pipeline/`, `scripts/`, `test/` and `viewer/src/` (with `viewer/index.html` and `viewer/styles.css`), and the capture procedure in `docs/CAPTURE_SOP_v2.md`. Design notes and sources: `docs/ROUND2_RESEARCH.md`. Our code is MIT licensed (`LICENSE`).

**Data:** our own video, filmed by team Claudus in our own space on 29 November 2026. No public dataset, third-party capture, pre-trained scene or AI-generated model is used. No paid API is used.

| Used as is | Version | Used for | Licence (all allow commercial use under their terms) |
|---|---|---|---|
| [COLMAP / pycolmap](https://github.com/colmap/colmap) | 4.2.1 | structure from motion | BSD-3-Clause |
| [Brush](https://github.com/ArthurBrussee/brush) | 0.3.0 | Gaussian splat training | Apache-2.0 |
| [Spark](https://github.com/sparkjsdev/spark), in `viewer/vendor/` | 2.4.0 | splat rendering, ray picking, `.spz` writing | MIT, © World Labs Technologies, Inc. |
| [three.js](https://github.com/mrdoob/three.js), in `viewer/vendor/` | r180 | 3D scene and camera | MIT, © three.js authors |
| [FFmpeg](https://ffmpeg.org) | 9.0 full build | video decoding, HDR tone mapping | GPL-3.0 (this build) |
| [OpenCV](https://opencv.org) (opencv-python-headless) | 5.0.0.93 | image operations | Apache-2.0 |
| [NumPy](https://numpy.org) | 2.4.6 | array maths | BSD-3-Clause |
| [plyfile](https://github.com/dranjan/python-plyfile) | 1.1.5 | splat file reading and writing (command-line tools only) | GPL-3.0 |
| [Playwright](https://github.com/microsoft/playwright) | 1.64.1 | packing step, browser tests, screen recording | Apache-2.0 |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | 2.0 | builds the submission PDF only (builder not in this repository) | AGPL-3.0 |
| [DJI Mimo](https://www.dji.com/mimo) | phone app | filming with the gimbal | DJI end user licence |
| [Cloudflare Pages](https://pages.cloudflare.com) | free plan | hosting the static app | Cloudflare terms of service |

The interface icons are our own drawings in the style of [Phosphor Icons](https://phosphoricons.com) (MIT).

## Rounds

| Branch | What is in it |
|---|---|
| [`round-1`](https://github.com/TheRealLaksh/namma-space-r1/tree/round-1) | Round 1: the free-roaming 3D model and web viewer |
| [`round-2`](https://github.com/TheRealLaksh/namma-space-r1/tree/round-2) | Round 2 (this branch): places, search and navigation |
