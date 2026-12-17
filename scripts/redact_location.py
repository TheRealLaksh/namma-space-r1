"""Blank the GPS position a phone wrote into a video's header, without touching picture or sound.

Usage: python scripts/redact_location.py <video> [<video> ...] [--check]

Phones store the filming position as text such as +12.3456+076.5432+030.000/ (ISO 6709). Those characters are replaced by
spaces in place, so the file keeps its size and every video and audio byte. With ffmpeg available the script proves it by
comparing the stream checksums before and after. --check only reports whether a file still carries a position.
"""
from __future__ import annotations

import argparse
import mmap
import re
import shutil
import subprocess
import sys
from pathlib import Path

ISO6709 = re.compile(rb"[+-]\d{2}\.\d{2,8}[+-]\d{3}\.\d{2,8}(?:[+-]\d{1,5}(?:\.\d{1,5})?)?(?:CRS[\w]+)?/")


def find_positions(path: Path) -> list[tuple[int, int]]:
    """(offset, length) of every position string in the file."""
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return [(m.start(), m.end() - m.start()) for m in ISO6709.finditer(data)]


def stream_checksums(path: Path) -> str | None:
    if not shutil.which("ffmpeg"):
        return None
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "streamhash",
                          "-hash", "md5", "-"], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def redact(path: Path) -> int:
    """Blanks every position string; returns how many there were. Raises if picture or sound changed."""
    found = find_positions(path)
    if not found:
        return 0
    before = stream_checksums(path)
    with path.open("r+b") as f:
        for offset, length in found:
            f.seek(offset)
            f.write(b" " * length)
    after = stream_checksums(path)
    if before != after:
        raise SystemExit(f"{path}: stream checksums changed, restore the original copy")
    return len(found)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("videos", type=Path, nargs="+")
    ap.add_argument("--check", action="store_true", help="report only")
    args = ap.parse_args()
    dirty = 0
    for path in args.videos:
        if args.check:
            n = len(find_positions(path))
            dirty += n > 0
            print(f"{path.name}: {'carries a position' if n else 'no position'}")
        else:
            n = redact(path)
            checks = stream_checksums(path)
            print(f"{path.name}: {n} position string(s) blanked; picture and sound unchanged" if n else f"{path.name}: no position found")
            if checks:
                print(checks)
    sys.exit(1 if args.check and dirty else 0)


if __name__ == "__main__":
    main()
