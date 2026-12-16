import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from tracker_mcp import server
from tracker_mcp.project import inspect_project, read_project_points
from tracker_mcp.video import read_tracks, write_tracks


class TrackerServerTests(unittest.TestCase):
    def setUp(self):
        storage = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(storage).resolve() / 'allowed'
        self.root.mkdir()
        self.outside = self.root.parent / 'outside'
        self.outside.mkdir()
        self.enterContext(patch.dict(os.environ, {'TRACKER_MCP_ALLOWED_ROOTS': str(self.root)}))

    def video(self, frame_count, hidden=()):
        source = self.root / 'source'
        source.mkdir()
        path = source / 'motion.avi'
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 10, (96, 72))
        try:
            self.assertTrue(writer.isOpened())
            texture = np.random.default_rng(4).integers(25, 250, (17, 17, 3), dtype=np.uint8)
            for frame in range(frame_count):
                image = np.zeros((72, 96, 3), dtype=np.uint8)
                x = 20 + min(frame, 15)
                if frame not in hidden:
                    image[24:41, x:x + 17] = texture
                writer.write(image)
        finally:
            writer.release()
        return path

    def trajectory(self):
        path = self.root / 'measurements.csv'
        rows = []
        for frame in range(6):
            rows.append(dict(track='ball', frame=frame, t_s=frame / 10, x_px=10 + frame,
                             y_px=22 - frame, status='review' if frame == 2 else 'tracked'))
        rows.append(dict(track='ruler', frame=0, t_s=0, x_px=0, y_px=0, status='anchor'))
        write_tracks(path, rows)
        return path

    def test_tool_schemas_include_new_and_legacy_tools(self):
        tools = {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}
        self.assertTrue({'list_tracker_roots', 'list_tracker_files', 'track_video_adaptive', 'analyze_tracker_csv',
                         'calibrate_tracker_camera', 'export_tracker_trk', 'track_video_points', 'track_video_rotor',
                         'track_video_regions', 'review_video_track_frames'}.issubset(tools))
        adaptive = tools['track_video_adaptive'].inputSchema['properties']
        self.assertEqual(adaptive['anchors']['items']['type'], 'object')

    def test_directory_listing_is_paginated_and_root_limited(self):
        (self.root / 'frames').mkdir()
        (self.root / 'camera.JPG').touch()
        (self.root / 'experiment.trk').touch()
        (self.root / 'private.ini').touch()
        self.assertEqual(server.list_tracker_roots(), {'roots': [str(self.root)]})
        first = server.list_tracker_files(str(self.root), limit=2)
        self.assertEqual(first['total'], 3)
        self.assertEqual([entry['name'] for entry in first['entries']], ['frames', 'camera.JPG'])
        second = server.list_tracker_files(str(self.root), offset=first['next_offset'], limit=2)
        self.assertEqual([entry['name'] for entry in second['entries']], ['experiment.trk'])
        self.assertIsNone(second['next_offset'])
        with self.assertRaises(PermissionError):
            server.list_tracker_files(str(self.outside))

    def test_adaptive_summary_includes_omitted_issues_and_preserves_csv(self):
        video = self.video(118, hidden=(112, 113, 114))
        path = self.root / 'full.csv'
        anchors = [{'track': 'ball', 'frame': 0, 'x_px': 28, 'y_px': 32}]
        result = server.track_video_adaptive(str(video), anchors, 0, 117, output_csv=str(path))
        self.assertEqual(result['row_count'], 118)
        self.assertEqual(result['returned_row_count'], 100)
        self.assertEqual(result['omitted_row_count'], 18)
        self.assertEqual(result['quality_counts']['lost'], 3)
        self.assertTrue({112, 115}.issubset(result['tracks']['ball']['review_frames']))
        self.assertEqual(len(read_tracks(path)), 118)
        with self.assertRaises(FileExistsError):
            server.track_video_adaptive(str(video), anchors, 0, 117, output_csv=str(path))
        with self.assertRaises(PermissionError):
            server.track_video_adaptive(str(video), anchors, 0, 117, output_csv=str(self.outside / 'full.csv'))

    def test_csv_analysis_selects_one_track_and_applies_calibration(self):
        csv_path = str(self.trajectory())
        result = server.analyze_tracker_csv(csv_path, 'ball', pixel_sigma_px=0, draws=100)
        self.assertEqual(result['unit'], 'px')
        self.assertEqual(result['frames'], [0, 1, 3, 4, 5])
        self.assertEqual(result['discarded_review_or_lost'], 1)
        self.assertEqual(result['y_world'], [-22, -21, -19, -18, -17])
        calibration = {'unit': 'm', 'keyframes': [dict(frame=0, xorigin_px=10, yorigin_px=22,
                                                       angle_deg=0, pixels_per_unit=10)]}
        result = server.analyze_tracker_csv(csv_path, 'ball', calibration, pixel_sigma_px=0, draws=100)
        self.assertEqual(result['unit'], 'm')
        self.assertAlmostEqual(result['velocity_x'][0], 1)
        with self.assertRaisesRegex(ValueError, 'not found'):
            server.analyze_tracker_csv(csv_path, 'missing')

    def test_bounded_summary_filters_source_frames_before_fitting(self):
        result = server.analyze_tracker_csv(str(self.trajectory()), 'ball', start_frame=1, end_frame=5,
                                            summary_only=True, draws=100)
        self.assertEqual((result['first_frame'], result['last_frame'], result['sample_count']), (1, 5, 4))
        self.assertEqual(result['discarded_review_or_lost'], 1)
        self.assertIn('polynomial_coefficients', result)
        self.assertNotIn('uncertainty_95', result)
        self.assertNotIn('frames', result)

    def test_geometry_analysis_rectifies_selected_track(self):
        geometry = {'corners': [[0, 0], [70, 0], [70, 40], [0, 40]],
                    'width': 7, 'height': 4, 'unit': 'm'}
        result = server.analyze_tracker_csv(str(self.trajectory()), 'ball', geometry=geometry,
                                            pixel_sigma_px=0, draws=100)
        self.assertTrue(result['rectified'])
        self.assertEqual(result['unit'], 'm')
        self.assertAlmostEqual(result['velocity_x'][0], 1, places=5)
        self.assertAlmostEqual(result['velocity_y'][0], 1, places=5)

    def test_camera_tool_rejects_unauthorized_input(self):
        photograph = self.outside / 'camera.png'
        photograph.touch()
        with self.assertRaises(PermissionError):
            server.calibrate_tracker_camera([str(photograph)], 9, 6)

    def test_export_references_video_relative_to_project_and_never_overwrites(self):
        project_dir = self.root / 'projects'
        project_dir.mkdir()
        path = project_dir / 'motion.trk'
        video = self.video(6)
        csv_path = self.trajectory()
        result = server.export_tracker_trk(str(video), str(csv_path), str(path))
        self.assertEqual(result['output_trk'], str(path))
        self.assertEqual((project_dir / inspect_project(path)['video_reference']).resolve(), video)
        self.assertEqual(read_project_points(path, 0)['rows'][0]['x_px'], 10)
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            server.export_tracker_trk(str(video), str(csv_path), str(path))
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
