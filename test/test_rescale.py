"""Tests for pipeline/rescale_config.py (stdlib unittest)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from rescale_config import rescale  # noqa: E402

CFG = {"scale": 0.4, "offset": [1.0, 1.2, -1.3], "eyeY": 1.4, "start": [0.5, -0.5], "bounds": [-1.0, 4.0, -3.0, 0.8], "speed": 1.3}


class RescaleTest(unittest.TestCase):
    def test_lengths_scale_and_eye_height_does_not(self):
        out = rescale(CFG, 1.25)
        self.assertAlmostEqual(out["scale"], 0.5)
        self.assertEqual(out["offset"], [1.25, 1.5, -1.625])
        self.assertEqual(out["start"], [0.625, -0.625])
        self.assertEqual(out["bounds"], [-1.25, 5.0, -3.75, 1.0])
        self.assertEqual(out["eyeY"], 1.4)
        self.assertEqual(out["scaleSource"], "measured")

    def test_two_rescales_compose(self):
        once = rescale(rescale(CFG, 1.1), 1.2)
        self.assertAlmostEqual(once["scale"], CFG["scale"] * 1.32)
        self.assertAlmostEqual(once["scaleFactorApplied"], 1.32)

    def test_the_input_is_not_modified_and_absurd_factors_are_rejected(self):
        rescale(CFG, 2.0)
        self.assertEqual(CFG["scale"], 0.4)
        with self.assertRaises(SystemExit):
            rescale(CFG, 9.0)


if __name__ == "__main__":
    unittest.main()
