import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from tracker_mcp.calibration import transform_points
from tracker_mcp.geometry import calibrate_camera, rectify_rows


SIZE = {'width_px': 640, 'height_px': 480}
MATRIX = np.array([[580., 0., 320.], [0., 585., 240.], [0., 0., 1.]])
RECTANGLE = {'width': 4, 'height': 2, 'unit': 'm',
             'corners': [[200, 100], [400, 100], [500, 300], [100, 300]]}


def world_coordinates(rows, calibration):
    return np.column_stack(transform_points([row['x_px'] for row in rows], [row['y_px'] for row in rows],
                                            np.arange(len(rows)), calibration))


class RectificationTests(unittest.TestCase):
    def test_perspective_origin_and_missing_samples(self):
        # The diagonal intersection of this trapezoid is (300, 500/3), not its centroid.
        rows = [{'x_px': x, 'y_px': y, 'status': 'tracked'} for x, y in RECTANGLE['corners']]
        rows.append({'x_px': '300', 'y_px': str(500 / 3), 'status': 'review'})
        rows.append({'x_px': '', 'y_px': None, 'status': 'lost'})
        converted, calibration = rectify_rows(rows, RECTANGLE, SIZE)
        np.testing.assert_allclose(world_coordinates(converted[:-1], calibration),
                                   [[0, 2], [4, 2], [4, 0], [0, 0], [2, 1]], atol=1e-10)
        self.assertEqual(calibration['unit'], 'm')
        self.assertEqual(len(calibration['keyframes']), 1)
        self.assertEqual(converted[-1], rows[-1])
        self.assertEqual(converted[-2]['status'], 'review')
        self.assertEqual(rows[-2]['x_px'], '300')
        json.dumps([converted, calibration], allow_nan=False)

    def test_undistort_before_homography(self):
        world = np.array([[0., 0.], [4., 0.], [4., 2.], [0., 2.], [1., .3], [2.5, 1.7]])
        xyz = np.column_stack((world, np.zeros(len(world))))
        distortion = np.array([-.32, .07, .001, -.003, .015])
        pixels, _ = cv2.projectPoints(xyz, np.array([.2, -.15, .12]), np.array([-2., -1., 5.]),
                                      MATRIX, distortion)
        pixels = pixels.reshape(-1, 2)
        geometry = dict(RECTANGLE, corners=pixels[:4].tolist(),
                        camera=dict(matrix=MATRIX.tolist(), distortion=distortion.tolist(), **SIZE))
        rows = [{'x_px': x, 'y_px': y} for x, y in pixels[4:]]
        converted, calibration = rectify_rows(rows, geometry, {})
        np.testing.assert_allclose(world_coordinates(converted, calibration), [[1, 1.7], [2.5, .3]], atol=1e-8)

    def test_invalid_geometry_and_vanishing_line(self):
        for invalid in [{'height': 0}, {'width': True}, {'width': float('inf')}, {'unit': ' '},
                        {'corners': RECTANGLE['corners'][::-1]}, {'corners': [[1, 1]] * 4},
                        {'corners': [[0, 0], [8, 4], [4, 0], [2, 5]]},
                        {'corners': [[0, 0], [80, 0], [40, 0], [2, 5]]},
                        {'corners': [[0, 0], [640, 0], [480, 120], [0, 120]]}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rectify_rows([], {**RECTANGLE, **invalid}, SIZE)
        with self.assertRaisesRegex(ValueError, 'vanishing line'):
            rectify_rows([{'x_px': 200, 'y_px': 0}], dict(RECTANGLE, corners=[
                [200, 100], [400, 100], [500, 200], [100, 200]]), SIZE)
        with self.assertRaises(ValueError):
            rectify_rows([{'x_px': float('nan'), 'y_px': 2}], RECTANGLE, SIZE)

    def test_camera_validation(self):
        camera = dict(matrix=MATRIX.tolist(), distortion=[0] * 5, **SIZE)
        for invalid in [{'width_px': 320}, {'matrix': np.zeros((3, 3))}, {'matrix': [[0]]},
                        {'distortion': [1]}, {'distortion': [0, 0, 0, float('nan')]}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rectify_rows([], dict(RECTANGLE, camera={**camera, **invalid}), SIZE)


class CameraTests(unittest.TestCase):
    def test_camera_from_tilted_chessboards(self):
        # Project the four outside corners of an 8 by 6 board using a known lens.
        grid = np.indices((6, 8)).sum(axis=0) % 2
        board = cv2.resize((grid * 255).astype('uint8'), (800, 600), interpolation=cv2.INTER_NEAREST)
        corners = np.array([[-4., -3., 0.], [4., -3., 0.], [4., 3., 0.], [-4., 3., 0.]])
        source = np.array([[0, 0], [800, 0], [800, 600], [0, 600]], np.float32) - .5
        rotations = [[.3, .1, 0], [-.25, .15, .12], [.05, -.3, -.1], [.2, -.2, .2], [-.3, -.05, 0]]
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for index, rotation in enumerate(rotations):
                image_points, _ = cv2.projectPoints(corners, np.array(rotation), np.array([0., 0., 12.]),
                                                     MATRIX, None)
                homography = cv2.getPerspectiveTransform(source, image_points.astype('float32'))
                image = cv2.warpPerspective(board, homography, (640, 480), borderValue=255)
                path = Path(folder) / f'棋盘-{index}.png'
                cv2.imencode('.png', image)[1].tofile(path)
                paths.append(str(path))
            result = calibrate_camera(paths + [paths[0]], 7, 5)
            self.assertEqual(result['views_used'], 5)
            self.assertEqual(result['views_total'], 6)
            self.assertLess(result['rms_px'], .5)
            self.assertEqual(len(result['per_view_rms_px']), 5)
            self.assertEqual(result['camera']['width_px'], 640)
            np.testing.assert_allclose(result['camera']['matrix'], MATRIX, atol=12)
            json.dumps(result, allow_nan=False)
            with self.assertRaisesRegex(ValueError, 'distinct'):
                calibrate_camera([paths[0]] * 3, 7, 5)
            cv2.imencode('.png', board)[1].tofile(paths[1])
            with self.assertRaisesRegex(ValueError, 'resolution'):
                calibrate_camera(paths, 7, 5)

    def test_translations_alone_cannot_determine_focal_length(self):
        grid = np.indices((6, 8)).sum(axis=0) % 2
        board = np.kron(grid, np.ones((40, 40), dtype=np.uint8)) * 255
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for offset in range(50, 130, 20):
                image = np.full((480, 640), 255, dtype=np.uint8)
                image[offset:offset + 240, offset:offset + 320] = board
                path = Path(folder) / f'{offset}.png'
                cv2.imencode('.png', image)[1].tofile(path)
                paths.append(str(path))
            with self.assertRaisesRegex(ValueError, 'inclinations'):
                calibrate_camera(paths, 7, 5)

    def test_invalid_pattern(self):
        with self.assertRaises(ValueError):
            calibrate_camera([], 7, 5)
        with self.assertRaises(ValueError):
            calibrate_camera(['a', 'b', 'c'], 2, 5)
