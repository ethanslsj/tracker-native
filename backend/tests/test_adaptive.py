import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from tracker_mcp.adaptive import track_adaptive
from tracker_mcp.video import FIELDS, read_frame, track_points


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        rng = np.random.default_rng(819)
        self.patch = rng.integers(30, 230, (25, 25), dtype=np.uint8)
        self.patch = cv2.GaussianBlur(self.patch, (3, 3), .5)

    def tearDown(self):
        self.temp.cleanup()

    def video(self, name, positions, hidden=(), lighting=False, duplicate=None, blur=False):
        path = Path(self.temp.name) / (name + '.avi')
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (640, 160))
        self.assertTrue(writer.isOpened())
        for i, (x, y) in enumerate(positions):
            image = np.full((160, 640), 20, dtype=np.uint8)
            if i not in hidden:
                patch = self.patch
                if blur and i > 0:
                    patch = cv2.filter2D(patch, -1, np.ones((1, 9), dtype=np.float32) / 9)
                image[y - 12:y + 13, x - 12:x + 13] = patch
            if duplicate is not None and i > 0:
                dx, dy = duplicate
                image[dy - 12:dy + 13, dx - 12:dx + 13] = self.patch
            if lighting and i > 0:
                image = np.clip(image.astype(float) * .65 + 55, 0, 255).astype(np.uint8)
            writer.write(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR))
        writer.release()
        return path

    def anchor(self, point, frame=0, name='ball'):
        return dict(track=name, frame=frame, x_px=point[0], y_px=point[1])

    def test_fast_motion_lighting_and_blur_outperform_optical_flow(self):
        positions = [(45 + 45 * i, 70 + i) for i in range(12)]
        path = self.video('fast', positions, lighting=True, blur=True)
        anchors = [self.anchor(positions[0])]
        result = track_adaptive(path, anchors, 0, 11)
        accepted = [r for r in result['rows'] if r['status'] in ('anchor', 'tracked')]
        errors = [np.hypot(r['x_px'] - positions[r['frame']][0], r['y_px'] - positions[r['frame']][1]) for r in accepted]
        old = track_points(path, anchors, 0, 11)
        old_good = [r for r in old['rows'] if r['status'] in ('anchor', 'tracked') and np.hypot(r['x_px'] - positions[r['frame']][0], r['y_px'] - positions[r['frame']][1]) < 2]
        self.assertEqual(len(accepted), len(positions))
        self.assertLess(max(errors), 1)
        self.assertGreater(len(accepted), len(old_good))

    def test_occlusion_emits_missing_coordinates_then_recovers(self):
        positions = [(60 + 30 * i, 75) for i in range(14)]
        path = self.video('occlusion', positions, hidden=(4, 5, 6, 7))
        anchors = [self.anchor(positions[0])]
        result = track_adaptive(path, anchors, 0, 13)
        rows = {r['frame']: r for r in result['rows']}
        for frame in (4, 5, 6, 7):
            self.assertEqual(rows[frame]['status'], 'lost')
            self.assertIsNone(rows[frame]['x_px'])
        self.assertEqual(rows[8]['reason'], 'reacquired')
        self.assertAlmostEqual(rows[13]['x_px'], positions[13][0], delta=.6)
        old = track_points(path, anchors, 0, 13)
        self.assertFalse(any(r['frame'] == 13 and r['status'] == 'tracked' for r in old['rows']))

    def test_equal_distractor_is_ambiguous_and_correction_restarts(self):
        positions = [(60 + 5 * i, 70) for i in range(5)]
        path = self.video('ambiguous', positions, duplicate=(120, 70))
        uncorrected = track_adaptive(path, [self.anchor(positions[0])], 0, 4)
        first = next(r for r in uncorrected['rows'] if r['frame'] == 1)
        self.assertEqual(first['reason'], 'ambiguous_match')
        self.assertIsNone(first['x_px'])
        result = track_adaptive(path, [self.anchor(positions[0]), self.anchor(positions[3], 3)], 0, 4)
        rows = {r['frame']: r for r in result['rows']}
        self.assertEqual(rows[1]['status'], 'tracked')
        self.assertAlmostEqual(rows[1]['x_px'], positions[1][0], delta=.6)
        self.assertEqual(rows[3]['status'], 'anchor')
        self.assertEqual(rows[3]['x_px'], positions[3][0])

    def test_multitrack_sampling_and_fractional_anchor(self):
        positions = [(60 + 4 * i, 70) for i in range(6)]
        path = self.video('sample', positions)
        anchors = [self.anchor((60.25, 70.25)), self.anchor((63.25, 73.25), name='offset')]
        result = track_adaptive(path, anchors, 0, 5, frame_step=3)
        for name in ('ball', 'offset'):
            rows = [r for r in result['rows'] if r['track'] == name]
            self.assertEqual([r['frame'] for r in rows], [0, 3, 5])
            self.assertEqual(set(rows[-1]), set(FIELDS))
            self.assertAlmostEqual(rows[-1]['x_px'], 80.25 + (3 if name == 'offset' else 0), delta=.5)

    def test_circular_motion_keeps_the_marker_on_the_rim(self):
        positions = [(round(160 + 55 * np.cos(i * .4)), round(78 + 55 * np.sin(i * .4))) for i in range(31)]
        path = self.video('rim', positions)
        anchors = [self.anchor(positions[i], i) for i in range(0, 31, 5)]
        result = track_adaptive(path, anchors, 0, 30)
        for row in result['rows']:
            target = positions[row['frame']]
            self.assertIsNotNone(row['x_px'])
            self.assertLess(np.hypot(row['x_px'] - target[0], row['y_px'] - target[1]), 1.5)

    def test_repeated_mismatch_with_manual_marks_excludes_background(self):
        path = self.video('fixed_texture', [(160, 70)] * 36)
        anchors = [self.anchor((150 if i % 2 else 170, 70), i * 5) for i in range(8)]
        result = track_adaptive(path, anchors, 0, 35)
        for row in result['rows']:
            if row['frame'] % 5:
                self.assertEqual(row['reason'], 'motion_conflict')
                self.assertEqual(row['status'], 'review')
                self.assertIsNone(row['x_px'])
            else:
                self.assertEqual(row['status'], 'anchor')

    def test_color_marker_against_equal_luminance_background(self):
        path = Path(self.temp.name) / 'chroma.avi'
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (360, 120))
        self.assertTrue(writer.isOpened())
        for frame in range(20):
            image = np.full((120, 360, 3), 120, dtype=np.uint8)
            cv2.circle(image, (30 + 14 * frame, 60), 9, (20, 190, 20), -1)
            writer.write(image)
        writer.release()
        rows = track_adaptive(path, [self.anchor((30, 60))], 0, 19)['rows']
        for row in rows:
            self.assertIn(row['status'], ('anchor', 'tracked'))
            self.assertAlmostEqual(row['x_px'], 30 + 14 * row['frame'], delta=1)

    def test_invalid_parameters_and_anchor_bounds(self):
        path = self.video('validation', [(60, 70)] * 2)
        anchors = [self.anchor((60, 70))]
        for options in ({'patch_size': 20}, {'search_radius': float('nan')}, {'frame_step': 0}):
            with self.assertRaises(ValueError):
                track_adaptive(path, anchors, 0, 1, **options)
        with self.assertRaises(ValueError):
            track_adaptive(path, [self.anchor((-1, 0))], 0, 1)

    def test_edge_anchor_and_low_texture_are_safe(self):
        path = self.video('edge', [(12, 12), (16, 16), (20, 20)])
        result = track_adaptive(path, [self.anchor((12, 12))], 0, 2)
        self.assertEqual(result['rows'][-1]['status'], 'tracked')
        self.assertAlmostEqual(result['rows'][-1]['x_px'], 20, delta=.6)
        result = track_adaptive(path, [self.anchor((500, 80))], 0, 2)
        self.assertEqual(result['rows'][-1]['reason'], 'template_texture_low')
        self.assertIsNone(result['rows'][-1]['x_px'])

    def test_decode_failure_returns_verified_prefix(self):
        path = self.video('decode', [(60, 70), (65, 70), (70, 70)])

        def fail_last(cv2_module, capture, frame):
            if frame == 2:
                raise ValueError('synthetic decode failure')
            return read_frame(cv2_module, capture, frame)

        with patch('tracker_mcp.adaptive.read_frame', side_effect=fail_last):
            result = track_adaptive(path, [self.anchor((60, 70))], 0, 2)
        self.assertEqual(result['decode_failed_at_frame'], 2)
        self.assertEqual([r['frame'] for r in result['rows']], [0, 1])

    def test_occlusion_never_opens_full_frame_reacquisition(self):
        positions = [(60, 70)] + [(500, 70)] * 8
        path = self.video('remote_distractor', positions, hidden=(1, 2, 3, 4))
        result = track_adaptive(path, [self.anchor(positions[0])], 0, 8)
        for row in result['rows'][1:]:
            self.assertIsNone(row['x_px'])
            self.assertEqual(row['status'], 'lost')

    def test_future_anchor_constrains_matching_to_curved_target(self):
        positions = [(60 + 12 * i, 70 + i * i) for i in range(6)]
        path = self.video('guided_curve', positions, duplicate=(125, 70))
        anchors = [self.anchor(positions[0]), self.anchor(positions[3], 3), self.anchor(positions[5], 5)]
        result = track_adaptive(path, anchors, 0, 5)
        for row in result['rows']:
            self.assertIsNotNone(row['x_px'])
            self.assertLess(np.hypot(row['x_px'] - positions[row['frame']][0], row['y_px'] - positions[row['frame']][1]), 1)

    def test_rotating_body_keeps_clicked_material_point_without_future_anchors(self):
        path = Path(self.temp.name) / 'rotating-body.avi'
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (240, 240))
        rng = np.random.default_rng(804)
        texture = cv2.GaussianBlur(rng.integers(35, 230, (101, 101), dtype=np.uint8), (3, 3), .7)
        image = np.full((240, 240), 20, np.uint8)
        image[70:171, 70:171] = texture
        positions = []
        for frame in range(100):
            angle = 65 * np.sin(frame * .12)
            transform = cv2.getRotationMatrix2D((120, 120), angle, 1)
            transform[:, 2] += (frame * .35, 6 * np.sin(frame * .06))
            positions.append(transform @ np.array([140, 120, 1]))
            rotated = cv2.warpAffine(image, transform, (240, 240), borderValue=20)
            writer.write(cv2.cvtColor(rotated, cv2.COLOR_GRAY2BGR))
        writer.release()
        result = track_adaptive(path, [self.anchor(positions[0])], 0, 99, patch_size=31)
        accepted = [row for row in result['rows'] if row['status'] in ('anchor', 'tracked')]
        self.assertGreaterEqual(len(accepted), 95)
        for row in accepted:
            self.assertLess(np.linalg.norm(np.array([row['x_px'], row['y_px']]) - positions[row['frame']]), 2)


if __name__ == '__main__':
    unittest.main()
