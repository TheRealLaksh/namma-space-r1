"""Tests for scripts/redact_location.py: only the position characters change."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import redact_location as rl  # noqa: E402

POSITION = "+12.3456+076.5432+030.000/"


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class RedactTest(unittest.TestCase):
    def test_the_position_is_blanked_and_the_streams_stay_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "clip.mov"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:duration=1", "-metadata",
                            f"location={POSITION}", "-movflags", "use_metadata_tags", str(video)], check=True)
            size = video.stat().st_size
            self.assertTrue(rl.find_positions(video))
            before = rl.stream_checksums(video)
            self.assertGreater(rl.redact(video), 0)
            self.assertEqual(rl.find_positions(video), [])
            self.assertEqual(video.stat().st_size, size)
            self.assertEqual(rl.stream_checksums(video), before)
            self.assertNotIn(POSITION.encode(), video.read_bytes())

    def test_a_file_without_a_position_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "clip.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:duration=1", str(video)], check=True)
            data = video.read_bytes()
            self.assertEqual(rl.redact(video), 0)
            self.assertEqual(video.read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
