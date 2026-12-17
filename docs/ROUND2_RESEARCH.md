# Round 2 research and design notes

Round 2 of Namma Space asks for **POI tagging, spatial search and obstacle-aware desktop navigation** on a 3D web twin. This note records what we reviewed, what we decided and why.

## 1. Starting point

Our Round 1 work was the reconstruction pipeline (sharp frames, COLMAP, Brush training, clean-up, placement) and a single-page viewer with free roaming inside a bounding box. It had no collision, navigation, places or search. Round 2 keeps the pipeline steps, adds measured scale, pose repair and held-out scoring to them, and rewrites the viewer as ES modules around a navigation grid.

## 2. The core problem

A Gaussian splat is a cloud of translucent ellipsoids. It has **no collision geometry**: there is no floor mesh and no wall surface to test against. Round 2 needs paths that stay on the floor and avoid walls and furniture, so we have to derive a walkable map from the splat.

### What the literature and tools do
* **NavGSim** ([arXiv 2603.15186](https://arxiv.org/html/2603.15186)) slices 3D Gaussians with horizontal planes at fixed height intervals (for example every 10 cm over the robot's height) and combines the slices into a 2D collision map. The paper reports keeping the collision-volume error within about 5 cm; we found no occupancy threshold or merging rule in it. We use the slicing idea and calibrate the threshold ourselves.
* **Splat-Nav** ([arXiv 2403.02751](https://arxiv.org/pdf/2403.02751)) plans safe corridors through the ellipsoids themselves for drones. It solves free flight in 3D; indoor walking is a 2D problem, so a grid planner is the right size.
* **PlayCanvas splat-transform** ([collision docs](https://developer.playcanvas.com/user-manual/splat-transform/collision/), [voxel format](https://developer.playcanvas.com/user-manual/splat-transform/voxel-format/)) turns a splat into a voxel structure for collision, starting from a seed point known to be inside. Our equivalent of that seed is the filmed camera path.
* **OctoMap** ([project page](https://octomap.github.io/)): visibility carving, where space a sensor ray passed through is free. We apply it to camera-to-point rays.

### Our method (`pipeline/build_navgrid.py`)
1. **Obstacles from sliced splats.** Every Gaussian is sliced analytically at heights from 12 cm to 1.6 m in 10 cm steps (the conditional 2D Gaussian), blurred by half a cell and rescaled so its mass is conserved, then added into a 5 cm grid. A cell is occupied when at least 3 slices of the walking band are covered, so a lone floater is not a wall while a table or a wall is.
2. **Threshold chosen from the data.** The coverage threshold is the one that best separates cells holding structure-from-motion surface points from cells the camera rays prove empty (Youden's J).
3. **Free space from the filmed path and rays.** A person walked along the camera path, so it is walkable. Camera-to-point rays carve free space, and cells that many rays crossed override the splat.
4. **Unknown stays unknown** and the planner treats it as blocked. The report says how much floor was directly observed.
5. **Body clearance.** Cells closer than 25 cm to anything not free are removed. The exception is a thin strip along the filmed path, which stays walkable so that narrow doorways the camera went through remain open.
6. **One walkable area, rooms proposed.** The connected area holding most of the walked path is kept. Seeds far from walls grow by walking distance into room proposals, which the tagging mode can rename.

### Planner (`viewer/src/nav/planner.js`)
8-connected A* with an octile heuristic and no corner cutting, a mild comfort cost near the edge of the walkable area, then line-of-sight string pulling and corner rounding that is kept only if the rounded piece is still clear. The unit tests compare it with plain Dijkstra on random maps (same cost when the comfort term is off) and require a 600 x 600 grid to be planned in under half a second.

## 3. Making the capture register well

* COLMAP 4 adds **ALIKED features and LightGlue matching** ([release notes](https://github.com/colmap/colmap/releases/tag/4.0.0)) and a global mapper derived from GLOMAP ([paper](https://arxiv.org/html/2407.20219v1)). The pipeline offers ALIKED as an option (`--poses aliked`); the submitted model uses SIFT.
* Phone video carries no focal length, so the pipeline passes it to COLMAP (`--focal-px`).
* A one-clip walk is matched sequentially with loop detection, and cameras solved in the wrong place are removed and registered again (`pipeline/repair_poses.py`, `pipeline/filter_poses.py`).
* Capture guides agree on the basics ([FreeGaussian](https://www.freegaussian.ai/blog/best-practices-capture), [Real Horizons](https://realhorizons.ai/blog/indoor-gaussian-splatting-capture-guide/)): move slowly, translate instead of spinning, pause at doorways, open doors fully, avoid mirrors, cover every surface from several positions. Our procedure is in `docs/CAPTURE_SOP_v2.md`.

## 4. Rendering and interaction decisions

* **Picking.** Spark's `SplatMesh.raycast` tests the ray against the splats ([docs](https://sparkjs.dev/docs/splat-mesh/)). We call it on a click or key press only, with a low opacity floor because indoor scans are translucent, and fall back to the floor plane when a ray misses.
* **Labels.** Name tags are DOM elements projected every frame. A tag is hidden when the navigation grid has no line of sight to the place's standing spot, which is cheap and handles walls.
* **Wayfinding** (following common venue guidance such as [Mappedin](https://www.mappedin.com/resources/blog/venue-wayfinding/)): a quiet map with a strong route line, short step summaries, search as you type with typo tolerance and synonyms, exact matches first, and a clear arrival state.
* **Mixed rendering.** Spark draws splats and ordinary three.js meshes in one pass, so the route ribbon and destination marker are plain meshes.

## 5. Mapping to the Round 2 judging criteria

| Criterion | What we built | How it is checked |
|---|---|---|
| Spatial indexing and POI tagging | Hash-grid point index, room raster on the navigation grid, places lifted from video frames, in-browser edit mode with export | Unit tests against brute force; `scripts/nav_eval.mjs` |
| Pathfinding accuracy | Sliced-splat occupancy, data-chosen threshold, ray carving, A* with string pulling | Every pair of places planned; route points outside the walkable area, detour, planning time, agreement with the filmed walk |
| Search UI and transition | Typo-tolerant synonym search ordered by walking distance on ties, route drawn on floor and map, Guide me and Jump there | Search unit tests, browser test |
| Code cleanliness and setup | Logic modules with no DOM, JavaScript and Python unit tests, one-command pipeline, README | `npm test`, `python -m unittest` |

## 6. Out of scope on purpose

AR navigation is a bonus for the finals only; Round 2 is judged on the desktop path. Stairs and multiple floors are not handled.
