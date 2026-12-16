import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from tracker_mcp.rotor import track_rotor


class RotorTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / 'rotor.avi'
        writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*'MJPG'), 30, (400, 360))
        self.assertTrue(writer.isOpened())
        self.truth = []
        for n in range(100):
            center = np.array([200 + round(16 * np.sin(.15*n)), 180 + round(25 * np.cos(.12*n))])
            angle = 2.4 * np.sin(.07*n)
            direction = np.array([np.sin(angle), np.cos(angle)])
            arm = np.rint((112 + 7 * np.sin(.09*n)) * direction).astype(int)
            self.truth.append(center + .67 * arm)
            image = np.full((360, 400), 190 + int(37 * np.cos(.17*n)), 'uint8')
            if n != 71:
                cv2.line(image, tuple(center - arm), tuple(center + arm), 45, 9)
                cv2.circle(image, tuple(center), 25, 38, -1)
            writer.write(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR))
        writer.release()

    def anchor(self, n):
        x, y = self.truth[n]
        return dict(track='rod', frame=n, x_px=x, y_px=y)

    def test_reversals_occlusion_and_manual_restart(self):
        result = track_rotor(self.path, [self.anchor(0), self.anchor(75)], 0, 99)
        for n, row in enumerate(result['rows']):
            if 71 <= n < 75:
                self.assertEqual(row['status'], 'lost')
                self.assertIsNone(row['x_px'])
            else:
                self.assertIn(row['status'], ('anchor', 'tracked'), n)
                self.assertLess(np.linalg.norm([row['x_px'], row['y_px']] - self.truth[n]), 2.2, n)

    def test_limits_and_multiple_points(self):
        other = dict(track='hub', frame=0, x_px=200, y_px=205)
        rows = track_rotor(self.path, [other, self.anchor(0)], 0, 16, 5, [200, 205])['rows']
        self.assertEqual([r['frame'] for r in rows if r['track'] == 'rod'], [0, 5, 10, 15, 16])
        self.assertEqual(len(rows), 10)
        for bad in ([400, 0], [1], [np.nan, 0]):
            with self.assertRaises(ValueError):
                track_rotor(self.path, [other], 0, 50, hub=bad)
        with self.assertRaises(ValueError):
            track_rotor(self.path, [other], 0, 100)
