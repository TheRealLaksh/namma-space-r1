"""capture_log.csv for the raw_capture folder, with the columns of the Techfest Round 2 sample.

Usage:
  python scripts/capture_log.py <raw_dir>              add a row for every video and photo; keeps everything you typed
  python scripts/capture_log.py <raw_dir> --check      list what is still missing or wrong
  python scripts/capture_log.py --template out.csv     write a file with the header only

Resolution, frame rate and duration are read from each file. The capture date and phone model are filled only when the
file's own metadata states them. Room and floor are suggested from the file name you chose (R01_GF_LivingRoom.mp4).
Everything else is for you to type: nothing is guessed.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

LOG_NAME = "capture_log.csv"
COLUMNS = ["file", "room", "floor", "device", "resolution_fps", "exposure_focus_locked", "lighting", "capture_date",
           "duration", "original_phone_filename", "notes"]
OPTIONAL = {"notes"}
VIDEO_EXT = {".mp4", ".mov"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic"}
IGNORED = {".ds_store", "thumbs.db", "desktop.ini"}
VIDEO_NAME = re.compile(r"^R\d{2}(_[A-Za-z0-9-]+)+\.(mp4|mov)$", re.IGNORECASE)      # R<nn>_<floor>_<Room>.mp4 or R04_Stairs.mp4
FLOORS = {"GF": "Ground", "FF": "First", "SF": "Second"}


def probe(path: Path) -> dict | None:
    """Facts stated by the file itself (through ffprobe), or None when it is not a readable video."""
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        return None
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        return None
    fmt = data.get("format", {})
    tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
    num, _, den = (video.get("avg_frame_rate") or "0/1").partition("/")
    return {
        "width": int(video.get("width", 0)), "height": int(video.get("height", 0)),
        "fps": float(num) / float(den or 1) if float(den or 1) else 0.0,
        "seconds": float(fmt.get("duration") or video.get("duration") or 0),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "hdr": video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
        "tags": tags,
    }


def clock(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def parse_clock(text: str) -> int | None:
    if not re.fullmatch(r"\d+(:\d{2}){1,2}", text.strip()):
        return None
    total = 0
    for part in text.strip().split(":"):
        total = total * 60 + int(part)
    return total


def resolution_label(info: dict) -> str:
    long, short = max(info["width"], info["height"]), min(info["width"], info["height"])
    size = "4K" if long >= 3840 else f"{short}p" if short in (720, 1080, 1440) else f"{info['width']}x{info['height']}"
    return f"{size} {round(info['fps'])}fps"


def metadata_date(tags: dict) -> str:
    for key in ("com.apple.quicktime.creationdate", "creation_time"):
        value = tags.get(key)
        if not value:
            continue
        try:
            when = datetime.fromisoformat(re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value.replace("Z", "+00:00")))
        except ValueError:
            continue
        if when.year < 2000:                                    # an unset camera clock
            continue
        return (when.astimezone() if key == "creation_time" else when).date().isoformat()
    return ""


def metadata_device(tags: dict) -> str:
    make = tags.get("com.apple.quicktime.make") or tags.get("com.android.manufacturer") or ""
    model = tags.get("com.apple.quicktime.model") or tags.get("com.android.model") or ""
    if model and make and make.lower() not in model.lower():
        return f"{make} {model}"
    return model


def from_name(name: str) -> tuple[str, str]:
    """(room, floor) as written in a name such as R01_GF_LivingRoom.mp4."""
    parts = Path(name).stem.split("_")[1:]
    floor = FLOORS.get(parts[0].upper(), "") if parts else ""
    if floor:
        parts = parts[1:]
    room = " ".join(re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", p) for p in parts)
    return room, floor


def media_files(raw: Path) -> list[Path]:
    return sorted((p for p in raw.iterdir() if p.name != LOG_NAME and p.name.lower() not in IGNORED), key=lambda p: p.name.lower())


def read_log(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = [{k: (v or "").strip() for k, v in row.items() if k is not None} for row in reader]
        return list(reader.fieldnames or []), rows


def write_log(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def update(raw: Path) -> list[dict]:
    """One row per media file: typed values are kept, measured values are read again from the file."""
    log = raw / LOG_NAME
    old = {r.get("file", ""): r for r in read_log(log)[1]} if log.exists() else {}
    rows = []
    for path in media_files(raw):
        ext = path.suffix.lower()
        if not path.is_file() or ext not in VIDEO_EXT | PHOTO_EXT:
            continue
        row = {c: "" for c in COLUMNS} | old.get(path.name, {}) | {"file": path.name}
        if ext in PHOTO_EXT:
            row |= {k: row[k] or v for k, v in {"resolution_fps": "photo", "exposure_focus_locked": "n/a", "duration": "n/a"}.items()}
        else:
            info = probe(path)
            if info:
                row["resolution_fps"], row["duration"] = resolution_label(info), clock(info["seconds"])
                room, floor = from_name(path.name)
                for key, value in (("room", room), ("floor", floor), ("device", metadata_device(info["tags"])),
                                   ("capture_date", metadata_date(info["tags"]))):
                    row[key] = row[key] or value
        rows.append(row)
    write_log(log, rows)
    return rows


def check(raw: Path) -> tuple[list[str], list[str]]:
    """(problems that block the submission, warnings) for a raw_capture folder."""
    problems, warnings = [], []
    if not raw.is_dir():
        return [f"raw capture folder {raw} does not exist: copy your unedited phone videos there"], warnings
    files = media_files(raw)
    videos = [p for p in files if p.suffix.lower() in VIDEO_EXT]
    if not videos:
        problems.append(f"no raw capture video in {raw}")
    for p in files:
        if not p.is_file() or p.suffix.lower() not in VIDEO_EXT | PHOTO_EXT:
            problems.append(f"raw_capture/{p.name}: only phone videos, photos and {LOG_NAME} belong in this folder")
    for p in videos:
        if not VIDEO_NAME.match(p.name):
            problems.append(f"raw_capture/{p.name}: name videos R<nn>_<floor>_<Room>.mp4, for example R01_GF_LivingRoom.mp4")
        if p.suffix.lower() == ".mov":
            warnings.append(f"raw_capture/{p.name}: the sample uses .mp4 names")
        info = probe(p)
        if info is None:
            problems.append(f"raw_capture/{p.name}: not a readable video")
            continue
        if info["tags"].get("encoder", "").startswith("Lavf"):
            problems.append(f"raw_capture/{p.name}: written by ffmpeg, so it is not the unedited phone file; copy the original")
        if info["hdr"]:
            warnings.append(f"raw_capture/{p.name}: HDR video was on; the pipeline converts it to standard colour")
        if any(str(info["tags"].get(k, "")).strip() for k in ("com.apple.quicktime.location.iso6709", "location")):
            warnings.append(f"raw_capture/{p.name}: carries the GPS position where it was filmed, visible to anyone who opens the shared "
                            "folder (turn location off for the camera, or run scripts/redact_location.py on the copy you upload)")
    log = raw / LOG_NAME
    if not log.exists():
        return problems + [f"{LOG_NAME} is missing: python scripts/capture_log.py {raw}"], warnings
    header, rows = read_log(log)
    if header != COLUMNS:
        return problems + [f"{LOG_NAME}: the header must be exactly {','.join(COLUMNS)}"], warnings
    names = [r["file"] for r in rows]
    present = {p.name for p in files}
    problems += [f"{LOG_NAME}: no row for {n}" for n in sorted(present - set(names))]
    problems += [f"{LOG_NAME}: row for {n}, which is not in the folder" for n in sorted(set(names) - present)]
    problems += [f"{LOG_NAME}: {n} has more than one row" for n in sorted({n for n in names if names.count(n) > 1})]
    for row in rows:
        empty = [c for c in COLUMNS if c not in OPTIONAL and not row.get(c)]
        if empty:
            problems.append(f"{LOG_NAME}: {row['file'] or '(no file name)'} has no {', '.join(empty)}")
        path = raw / row["file"]
        if row["file"] in present and path.suffix.lower() in VIDEO_EXT and row["duration"]:
            info, typed = probe(path), parse_clock(row["duration"])
            if info and (typed is None or abs(typed - info["seconds"]) > 2):
                problems.append(f"{LOG_NAME}: duration of {row['file']} does not match the file (run the generator again)")
    return problems, warnings


def totals(raw: Path) -> dict:
    """How much was captured, measured from the files."""
    videos = [p for p in media_files(raw) if p.suffix.lower() in VIDEO_EXT]
    infos = [i for i in (probe(p) for p in videos) if i]
    return {"videos": len(videos), "photos": sum(1 for p in media_files(raw) if p.suffix.lower() in PHOTO_EXT),
            "seconds": sum(i["seconds"] for i in infos)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw", type=Path, nargs="?")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--template", type=Path)
    args = ap.parse_args()
    if args.template:
        write_log(args.template, [])
        print("wrote", args.template)
        return
    if not args.raw or not args.raw.is_dir():
        sys.exit("give the folder that holds your raw phone videos")
    if not args.check:
        print(f"{len(update(args.raw))} rows in {args.raw / LOG_NAME}")
    problems, warnings = check(args.raw)
    for w in warnings:
        print("warning:", w)
    for p in problems:
        print("missing:", p)
    if args.check and problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
