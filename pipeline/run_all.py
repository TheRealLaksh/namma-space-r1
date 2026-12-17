"""One command from a phone video to a deployable twin with navigation: the Round 3 on-site pipeline.

Usage:
  python pipeline/run_all.py data/raw_capture data/venue1          (a folder of clips, one per room, processed together)
  python pipeline/run_all.py data/room.mp4 data/venue1 [--frames 900] [--steps 30000] [--poses sift|aliked]
                             [--scale-factor 1.0] [--stage viewer/assets] [--force] [--from-step poses]

Steps (each one is skipped when its output already exists, unless --force or --from-step names it):
  frames   ffmpeg: sharp frames, HDR tone mapped
  poses    COLMAP on the GPU (pipeline/run_colmap_gpu.ps1), wrongly placed cameras dropped (filter_poses.py),
           then the registration quality gate
  train    Brush: Gaussian splat training
  clean    drop floaters and spherical-harmonic bands
  config   placement from the camera path (real vertical, floor, scale, start pose)
  floaters drop splats hanging in space the cameras saw through (remove_floaters.py)
  navgrid  walkable grid, room proposals and the floor-coverage gate
  pack     .ply -> .spz for the web
  stage    copy model, config and grid into the viewer folder

Timings and the quality gate result are written to <workdir>/run_report.json so the time budget of a venue is on record.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
BRUSH = ROOT / "tools" / "brush" / "app" / "brush_app.exe"
STEPS = ["frames", "poses", "train", "clean", "config", "floaters", "navgrid", "pack", "stage"]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("\n$", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def clips(source: Path) -> list[Path]:
    """The video itself, or every video in a raw_capture folder in name order (R01_..., R02_...)."""
    if not source.is_dir():
        return [source]
    found = sorted((p for p in source.iterdir() if p.suffix.lower() in (".mp4", ".mov")), key=lambda p: p.name.lower())
    if not found:
        sys.exit(f"no .mp4 or .mov in {source}")
    return found


def seconds_of(video: Path) -> float:
    import cv2
    cap = cv2.VideoCapture(str(video))
    seconds = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
    cap.release()
    return seconds


def extract_all(videos: list[Path], images: Path, target: int) -> None:
    """Frames from every clip, shared out by length and numbered in filming order. The raw files are only read."""
    lengths = [seconds_of(v) for v in videos]
    images.mkdir(parents=True, exist_ok=True)
    number = 0
    lists = images.parent / "clips"                          # one frame list per clip: clips may come from different phones
    shutil.rmtree(lists, ignore_errors=True)
    lists.mkdir()
    for k, (video, length) in enumerate(zip(videos, lengths)):
        part = images.parent / f"_clip{k:02d}"
        shutil.rmtree(part, ignore_errors=True)
        share = target if len(videos) == 1 else max(30, round(target * length / sum(lengths)))
        run([PY, ROOT / "pipeline" / "extract_frames.py", video, part, "--target", share, "--width", 1600])
        names = []
        for frame in sorted(part.glob("frame_*.jpg")):
            names.append(f"frame_{number:05d}.jpg")
            frame.replace(images / names[-1])
            number += 1
        (lists / f"{k:02d}_{video.stem}.txt").write_text("\n".join(names) + "\n")
        shutil.rmtree(part, ignore_errors=True)
    print(f"{number} frames from {len(videos)} clip(s)")


def publish_measurements(work: Path, root: Path) -> None:
    """Copies this run's reports and map picture to where the abstract and the video read them, so they match the staged model."""
    for src, targets in (("run_report.json", ["docs/run_report.json"]), ("nav_report.json", ["docs/nav_report.json"]),
                         ("navgrid.png", ["docs/figs/navgrid.png", "video/figs_r2/navgrid.png"])):
        for target in targets:
            if (work / src).exists():
                (root / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(work / src, root / target)
    print("measurements copied to docs/ (now tag places, then run scripts/nav_eval.mjs)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--frames", type=int, default=0, help="frames to keep; 0 = about 3 per second of video, between 300 and 1000")
    ap.add_argument("--steps", type=int, default=30000, help="Brush training steps")
    ap.add_argument("--max-splats", type=int, default=2_000_000, help="upper limit on Gaussians (GPU memory and web size)")
    ap.add_argument("--web-splats", type=int, default=1_400_000,
                    help="splats kept for the web model (about 17 bytes each in .spz; static hosts cap files near 25 MiB)")
    ap.add_argument("--sh-degree", type=int, default=0, choices=[0, 1, 2, 3],
                    help="view-dependent colour while training; the web file keeps base colour only, so 0 trains what is shipped")
    ap.add_argument("--holdout", type=int, default=20, help="keep every Nth frame out of training and score it (0 = train on all)")
    ap.add_argument("--poses", choices=["sift", "aliked"], default="sift")
    ap.add_argument("--focal-px", type=float, default=0.0,
                    help="focal length in pixels at the 1600 px frame width, e.g. 1160 for an iPhone main camera in video; 0 = unknown")
    ap.add_argument("--matcher", choices=["auto", "sequential", "exhaustive"], default="auto",
                    help="auto = every pair for short captures, neighbouring frames plus loop detection for long ones")
    ap.add_argument("--mapper", choices=["mapper", "global_mapper"], default="global_mapper",
                    help="COLMAP global mapper (fast) or the incremental mapper; the other one is tried when too few frames survive")
    ap.add_argument("--scale-factor", type=float, default=None, help="measured scale factor (see rescale_config.py)")
    ap.add_argument("--doors", type=Path, default=None, help="doors that were shut in early shots (see pipeline/door_masks.py)")
    ap.add_argument("--start-frame", default=None, help="frame whose position and heading the visitor starts from")
    ap.add_argument("--scale-marks", type=Path, default=None, help="known floor distances marked on frames (see scripts/scale_from_floor.py)")
    ap.add_argument("--stage", type=Path, default=ROOT / "viewer" / "assets")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--from-step", choices=STEPS, default=None, help="rerun from this step on")
    ap.add_argument("--min-registered", type=float, default=0.85)
    ap.add_argument("--levels", action="store_true", help="the venue has steps or floors at different heights (stage, stepped aisles)")
    ap.add_argument("--no-floaters", action="store_true", help="skip the camera-ray floater removal")
    ap.add_argument("--no-fallback", action="store_true", help="do not try the global mapper when too few frames register")
    ap.add_argument("--min-floor", type=float, default=0.70)
    args = ap.parse_args()

    work: Path = args.work
    levels = ["--levels"] if args.levels else []
    work.mkdir(parents=True, exist_ok=True)
    out = work / "out"
    out.mkdir(exist_ok=True)
    report_path = work / "run_report.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else {"timings_s": {}}
    first = STEPS.index(args.from_step) if args.from_step else None

    def wanted(step: str, produced: Path) -> bool:
        if args.force or (first is not None and STEPS.index(step) >= first):
            return True
        return not produced.exists()

    def timed(step: str, fn) -> None:
        t0 = time.time()
        fn()
        report["timings_s"][step] = round(time.time() - t0, 1)
        report_path.write_text(json.dumps(report, indent=2))

    images = work / "images"
    videos = clips(args.video)
    params = report.setdefault("params", {})              # what was really used, quoted by the abstract
    if args.frames <= 0:
        seconds = sum(seconds_of(v) for v in videos)
        args.frames = int(min(1000, max(300, round(3 * seconds))))
        print(f"{seconds:.0f} s of video: keeping {args.frames} frames")
    if wanted("frames", images / "frame_00000.jpg"):
        shutil.rmtree(images, ignore_errors=True)
        params.update(clips=len(videos), frames_target=args.frames, frame_width=1600)
        timed("frames", lambda: extract_all(videos, images, args.frames))

    sparse0 = work / "brush_dataset" / "sparse" / "0"

    def solve(mapper: str) -> int:
        """Camera poses with one COLMAP mapper, wrongly placed cameras removed; returns how many good cameras are left."""
        focal = ["-FocalPx", args.focal_px] if args.focal_px else []
        run(["powershell", "-NoProfile", "-File", ROOT / "pipeline" / "run_colmap_gpu.ps1", work, "-Matcher", args.matcher,
             "-Features", args.poses, "-Mapper", mapper, *focal, *(["-Levels"] if args.levels else [])])
        run([PY, ROOT / "pipeline" / "filter_poses.py", sparse0, "--report", work / "pose_filter_report.json"])
        return gate_registered(sparse0)

    if args.matcher == "auto":                                   # every pair grows with the square of the frame count
        args.matcher = "exhaustive" if args.frames <= 350 else "sequential"
    posed = wanted("poses", sparse0 / "images.bin")
    if posed:
        params.update(features=args.poses, matcher=args.matcher, mapper=args.mapper, focal_prior_px=args.focal_px)
        timed("poses", lambda: solve(args.mapper))
    n_frames = len(list(images.glob("*.jpg")))
    registered = gate_registered(sparse0)
    if posed and registered < args.min_registered * n_frames and not args.no_fallback:
        # the two mappers fail in different ways (one splits a walk into pieces, the other misplaces frames): try the other
        other = "global_mapper" if args.mapper == "mapper" else "mapper"
        print(f"only {registered} of {n_frames} frames usable with {args.mapper}: trying {other}")
        keep = work / "brush_dataset_first"
        shutil.rmtree(keep, ignore_errors=True)
        shutil.move(str(work / "brush_dataset"), str(keep))
        alt = solve(other)
        report["fallback"] = {args.mapper: registered, other: alt}
        if alt <= registered:
            shutil.rmtree(work / "brush_dataset", ignore_errors=True)
            shutil.move(str(keep), str(work / "brush_dataset"))
            print(f"{other} kept {alt} cameras, no better: keeping the {args.mapper} result")
        else:
            registered = alt
            params["mapper"] = other
            print(f"{other} kept {alt} of {n_frames} cameras: using it")
    if (work / "pose_repair_report.json").exists():
        report["pose_repair"] = json.loads((work / "pose_repair_report.json").read_text())
    if (work / "pose_filter_report.json").exists():
        report["pose_filter"] = {k: v for k, v in json.loads((work / "pose_filter_report.json").read_text()).items() if k != "dropped"}
    report["frames"], report["registered"] = n_frames, registered
    ratio = registered / max(n_frames, 1)
    report["registered_pct"] = round(100 * ratio, 1)
    if ratio < args.min_registered:
        print(f"\nQUALITY GATE: only {100 * ratio:.0f}% of frames registered (need {100 * args.min_registered:.0f}%). "
              "Film the weakest room again with the same SOP and re-run; rooms merge through shared doorways.")

    raw = out / "scene.ply"
    if wanted("train", raw):
        masks = work / "brush_dataset" / "masks"
        shutil.rmtree(masks, ignore_errors=True)
        if args.doors:                                              # hide doors in the shots where they stood shut
            placed = work / "door_config.json"
            run([PY, ROOT / "pipeline" / "make_config.py", sparse0, raw, placed])
            if args.scale_marks:
                run([PY, ROOT / "scripts" / "scale_from_floor.py", args.scale_marks, sparse0, "--config", placed])
            run([PY, ROOT / "pipeline" / "door_masks.py", args.doors, sparse0, placed, masks])
        params["doors_masked"] = bool(args.doors)
        params.update(train_steps=args.steps, max_splats=args.max_splats, sh_degree=args.sh_degree, heldout_every=args.holdout)
        held = ["--eval-split-every", args.holdout, "--eval-every", args.steps, "--eval-save-to-disk"] if args.holdout else []
        shutil.rmtree(out / f"eval_{args.steps}", ignore_errors=True)
        timed("train", lambda: run([BRUSH, work / "brush_dataset", "--total-steps", args.steps, "--max-splats", args.max_splats,
                                     "--max-resolution", 1600, "--sh-degree", args.sh_degree, "--export-path", out,
                                     "--export-name", "scene.ply", *held]))
        if args.holdout:                                            # quality on views the model never trained on
            run([PY, ROOT / "pipeline" / "eval_renders.py", out / f"eval_{args.steps}", work / "brush_dataset" / "images",
                 "--report", work / "eval_report.json"])
    if (work / "eval_report.json").exists():
        report["heldout_quality"] = json.loads((work / "eval_report.json").read_text())
    clean = out / "scene_clean.ply"
    if wanted("clean", clean):
        params["web_splats"] = args.web_splats
        timed("clean", lambda: run([PY, ROOT / "pipeline" / "clean_splat.py", raw, clean, "--min-opacity", 0.05,
                                    "--max-count", args.web_splats]))
    cfg = out / "config.json"
    if wanted("config", cfg):
        timed("config", lambda: run([PY, ROOT / "pipeline" / "make_config.py", sparse0, clean, cfg]))
        if args.scale_factor:
            run([PY, ROOT / "pipeline" / "rescale_config.py", cfg, args.scale_factor])
        if args.scale_marks:                                        # floor points a known distance apart, marked on frames
            run([PY, ROOT / "scripts" / "scale_from_floor.py", args.scale_marks, sparse0, "--config", cfg,
                 "--report", work / "scale_report.json"])
    if (work / "scale_report.json").exists():
        report["scale"] = {k: v for k, v in json.loads((work / "scale_report.json").read_text()).items() if k != "pairs"}
    final = out / "scene_final.ply"
    if wanted("floaters", final):
        params["floater_removal"] = not args.no_floaters
        params["floor_levels"] = args.levels
        if args.no_floaters:
            shutil.copy2(clean, final)
        else:
            timed("floaters", lambda: run([PY, ROOT / "pipeline" / "remove_floaters.py", clean, cfg, sparse0, final, "--report", work / "floaters_report.json", *levels]))
    if wanted("floaters", final) or args.from_step:                  # eye height, first view and background, from this capture
        extra = ["--start-frame", args.start_frame] if args.start_frame else []
        run([PY, ROOT / "pipeline" / "view_settings.py", cfg, sparse0, final, *extra, *levels])
    nav = out / "nav.json"
    if wanted("navgrid", nav):
        timed("navgrid", lambda: run([PY, ROOT / "pipeline" / "build_navgrid.py", final, cfg, nav, "--sparse", sparse0,
                                       "--report", work / "nav_report.json", "--png", work / "navgrid.png", *levels]))
    stats = json.loads((work / "nav_report.json").read_text()) if (work / "nav_report.json").exists() else {}
    report["nav"] = stats
    floor = stats.get("floor_observed_pct_of_navigable", 0) / 100
    if floor < args.min_floor:
        print(f"\nQUALITY GATE: only {100 * floor:.0f}% of the walkable floor was observed (need {100 * args.min_floor:.0f}%). "
              "Film the floor again with the lens tilted down.")
    spz = out / "scene.spz"
    if wanted("pack", spz):
        timed("pack", lambda: run(["node", ROOT / "pipeline" / "ply_to_spz.mjs", final, spz]))
    # staging always runs: the viewer already holds files, and they must be replaced by this run's
    args.stage.mkdir(parents=True, exist_ok=True)
    for src, name in [(spz, "scene.spz"), (cfg, "config.json"), (nav, "nav.json"), (out / "zones.auto.json", "zones.auto.json")]:
        if src.exists():
            shutil.copy2(src, args.stage / name)
    print("staged into", args.stage)
    report["gate_passed"] = bool(ratio >= args.min_registered and floor >= args.min_floor)
    report["total_s"] = round(sum(report["timings_s"].values()), 1)
    report_path.write_text(json.dumps(report, indent=2))
    if args.stage.resolve() == (ROOT / "viewer" / "assets").resolve():
        publish_measurements(work, ROOT)
    print("\n" + json.dumps({k: report[k] for k in ("registered_pct", "gate_passed", "total_s", "timings_s")}, indent=2))


def gate_registered(sparse_dir: Path) -> int:
    """Number of registered images in a COLMAP model (0 if there is none)."""
    if not (sparse_dir / "images.bin").exists():
        return 0
    import pycolmap
    return len(pycolmap.Reconstruction(str(sparse_dir)).images)


if __name__ == "__main__":
    main()
