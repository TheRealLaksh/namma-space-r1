"""One raw video per room: frames from every clip in filming order, and no walked path drawn across a jump."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import run_all  # noqa: E402
from build_navgrid import draw_disc_path  # noqa: E402


class WalkedPath(unittest.TestCase):
    grid = {"res": 0.05, "x0": 0.0, "z0": 0.0}

    def paint(self, points):
        mask = np.zeros((100, 100), np.uint8)
        draw_disc_path(mask, np.array(points, float), self.grid, 0.10)
        return mask

    def test_neighbouring_positions_are_joined(self):
        self.assertEqual(self.paint([[1.0, 1.0], [1.6, 1.0]])[20, 26], 1)

    def test_a_jump_between_clips_is_not_joined(self):
        mask = self.paint([[1.0, 1.0], [4.0, 1.0]])
        self.assertEqual(mask[20, 50], 0)
        self.assertEqual((mask[20, 20], mask[20, 80]), (1, 1))


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is not installed")
class Clips(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.raw = self.tmp / "raw"
        self.raw.mkdir()
        for name, seconds in (("R02_GF_Hall.mp4", 2), ("R01_GF_Room.mp4", 4)):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30", "-t", str(seconds),
                            "-pix_fmt", "yuv420p", str(self.raw / name)], check=True)
        (self.raw / "capture_log.csv").write_text("file\n")

    def test_folder_is_read_in_name_order(self):
        self.assertEqual([v.name for v in run_all.clips(self.raw)], ["R01_GF_Room.mp4", "R02_GF_Hall.mp4"])
        one = self.raw / "R01_GF_Room.mp4"
        self.assertEqual(run_all.clips(one), [one])

    def test_frames_are_numbered_through_all_clips_and_raw_files_stay_untouched(self):
        before = {p.name: p.read_bytes() for p in self.raw.iterdir()}
        images = self.tmp / "work" / "images"
        run_all.extract_all(run_all.clips(self.raw), images, 90)
        names = sorted(p.name for p in images.glob("*.jpg"))
        self.assertEqual(names, [f"frame_{i:05d}.jpg" for i in range(len(names))])
        self.assertGreaterEqual(len(names), 80)
        self.assertEqual({p.name: p.read_bytes() for p in self.raw.iterdir()}, before)
        self.assertEqual(sorted(p.name for p in images.parent.iterdir()), ["clips", "images"])
        lists = sorted((images.parent / "clips").iterdir())           # one list per clip, so each phone gets its own camera
        self.assertEqual([p.name for p in lists], ["00_R01_GF_Room.txt", "01_R02_GF_Hall.txt"])
        self.assertEqual([n for p in lists for n in p.read_text().split()], names)

    def test_measurements_of_a_run_are_copied_where_the_abstract_reads_them(self):
        work, root = self.tmp / "work2", self.tmp / "project"
        work.mkdir()
        for name in ("run_report.json", "nav_report.json", "navgrid.png"):
            (work / name).write_text(name)
        run_all.publish_measurements(work, root)
        for target in ("docs/run_report.json", "docs/nav_report.json", "docs/figs/navgrid.png", "video/figs_r2/navgrid.png"):
            self.assertTrue((root / target).is_file(), target)


if __name__ == "__main__":
    unittest.main()
