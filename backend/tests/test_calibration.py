import unittest

import numpy as np

from tracker_mcp.calibration import analyze_calibrated_rows, calibration_at, make_keyframe, transform_points, validate_calibration


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.cal = {"unit": "m", "keyframes": [
            make_keyframe(0, (10, 20), (0, 0), (100, 0), 2, "m"),
            make_keyframe(10, (20, 20), (0, 0), (100, 0), 2, "m"),
        ]}

    def test_world_transform_and_keyframe_interpolation(self):
        middle = calibration_at(self.cal, 5)
        self.assertAlmostEqual(middle["xorigin_px"], 15)
        x, y = transform_points([65], [20], [5], self.cal)
        self.assertAlmostEqual(x[0], 1)
        self.assertAlmostEqual(y[0], 0)

    def test_angle_interpolation_uses_short_arc(self):
        cal = validate_calibration({"unit": "m", "keyframes": [
            {"frame": 0, "xorigin_px": 0, "yorigin_px": 0, "angle_deg": 179, "pixels_per_unit": 10},
            {"frame": 10, "xorigin_px": 0, "yorigin_px": 0, "angle_deg": -179, "pixels_per_unit": 10},
        ]})
        angle = calibration_at(cal, 5)["angle_deg"]
        self.assertAlmostEqual(abs(angle), 180)

    def test_monte_carlo_intervals_are_finite_and_expand_with_noise(self):
        rows = [{"frame": i, "t_s": i / 10, "x_px": 10 + i * 2 + .2 * i * i, "y_px": 20,
                 "status": "tracked"} for i in range(8)]
        exact = analyze_calibrated_rows(rows, self.cal, pixel_sigma_px=0, draws=120)
        noisy = analyze_calibrated_rows(rows, self.cal, pixel_sigma_px=1, draws=120)
        self.assertTrue(np.isfinite(noisy["velocity_x"]).all())
        exact_width = np.mean(exact["uncertainty_95"]["x_world"]["half_width_95"])
        noisy_width = np.mean(noisy["uncertainty_95"]["x_world"]["half_width_95"])
        self.assertGreater(noisy_width, exact_width)
        self.assertEqual(noisy["polynomial_coefficients"]["x"]["low_95"].__len__(), 3)

    def test_review_and_lost_rows_are_excluded(self):
        rows = [{"frame": i, "t_s": i / 10, "x_px": 10 + i, "y_px": 20, "status": "tracked"} for i in range(8)]
        rows[2]["status"] = "review"
        rows[4]["status"] = "lost"
        result = analyze_calibrated_rows(rows, self.cal, draws=100)
        self.assertEqual(result["sample_count"], 6)
        self.assertEqual(result["discarded_review_or_lost"], 2)

    def test_duplicate_calibration_frames_rejected(self):
        bad = {"unit": "m", "keyframes": [self.cal["keyframes"][0], self.cal["keyframes"][0]]}
        with self.assertRaises(ValueError):
            validate_calibration(bad)


if __name__ == "__main__":
    unittest.main()
