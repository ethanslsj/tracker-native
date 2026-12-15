import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

import cv2
import numpy as np

from tracker_mcp.webapp import SESSIONS, _cleanup_expired_sessions, serve


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video = self.root / "sample.avi"
        writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (96, 72))
        rng = np.random.default_rng(20)
        patch = rng.integers(0, 256, (20, 20), dtype=np.uint8)
        for i in range(8):
            frame = np.zeros((72, 96, 3), dtype=np.uint8)
            x = 20 + 2 * i
            frame[24:44, x:x + 20, :] = patch[:, :, None]
            writer.write(frame)
        writer.release()
        self.server = serve(port=0)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def post(self, path, payload, content_type="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        request = Request(self.base + path, data=data, headers={"Content-Type": content_type}, method="POST")
        return urlopen(request)

    def test_local_review_flow_upload_track_calibrate_analyze_export_and_close(self):
        with self.post("/upload?name=sample.avi", self.video.read_bytes(), "application/octet-stream") as response:
            uploaded = json.loads(response.read())
        session = uploaded["session"]
        frame = urlopen(f"{self.base}/frame?session={session}&frame=3")
        self.assertEqual(frame.headers.get_content_type(), "image/jpeg")
        self.assertTrue(frame.read().startswith(b"\xff\xd8"))

        with self.post("/track", {"session": session, "start": 0, "end": 5, "step": 1,
                                   "anchors": [{"track": "block", "frame": 0, "x_px": 28, "y_px": 32}]}) as response:
            tracked = json.loads(response.read())
        self.assertEqual(len(tracked["rows"]), 6)
        self.assertTrue(all(row["reason"] is not None for row in tracked["rows"]))

        with self.post("/calibration", {"session": session, "frame": 0, "origin": [10, 20],
                                        "p1": [0, 0], "p2": [100, 0], "length": 2, "unit": "m"}) as response:
            keyframe = json.loads(response.read())
        with self.post("/analysis", {"session": session, "rows": tracked["rows"],
                                     "calibration": {"unit": "m", "keyframes": [keyframe]},
                                     "point_sigma": 0.3, "draws": 100, "degree": 2}) as response:
            analysis = json.loads(response.read())
        self.assertEqual(analysis["sample_count"], 6)
        self.assertIn("low_95", analysis["uncertainty_95"]["x_world"])

        with self.post("/export", {"session": session, "rows": tracked["rows"]}) as response:
            self.assertEqual(response.headers.get_content_type(), "text/csv")
            self.assertIn("attachment", response.headers.get("Content-Disposition", ""))
            exported = list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
        self.assertEqual(len(exported), 6)
        self.assertIn("reason", exported[0])

        with self.post("/close", {"session": session}) as response:
            self.assertTrue(json.loads(response.read())["closed"])
        self.assertNotIn(session, SESSIONS)

    def test_page_lists_separate_track_analysis_and_review_reason(self):
        page = urlopen(self.base + "/").read().decode("utf-8")
        self.assertIn('id="trackName"', page)
        self.assertIn("复核原因", page)
        script = urlopen(self.base + "/review.js").read().decode("utf-8")
        self.assertIn('navigator.sendBeacon("/close"', script)
        self.assertIn("rows.filter(a => a.track === value('trackName'))", script)
        self.assertIn("button.textContent = label", script)
        self.assertIn("a.reason", script)

    def test_scene_change_pauses_point_track(self):
        cut_video = self.root / "cut.avi"
        writer = cv2.VideoWriter(str(cut_video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (96, 72))
        rng = np.random.default_rng(21)
        patch = rng.integers(0, 256, (20, 20), dtype=np.uint8)
        first = np.zeros((72, 96, 3), dtype=np.uint8)
        first[24:44, 20:40, :] = patch[:, :, None]
        writer.write(first)
        writer.write(np.full((72, 96, 3), 255, dtype=np.uint8))
        writer.write(np.full((72, 96, 3), 255, dtype=np.uint8))
        writer.release()
        from tracker_mcp.video import track_points
        result = track_points(cut_video, [{"track": "block", "frame": 0, "x_px": 28, "y_px": 32}], 0, 2)
        cut_row = next(row for row in result["rows"] if row["frame"] == 1)
        self.assertEqual(cut_row["status"], "review")
        self.assertEqual(cut_row["reason"], "possible_scene_change")

    def test_expired_session_files_are_removed(self):
        directory = self.root / "expired-session"
        directory.mkdir()
        video = directory / "video.avi"
        video.write_bytes(b"expired")
        import os
        import time
        old = time.time() - 13 * 60 * 60
        os.utime(video, (old, old))
        SESSIONS["expired-test"] = video
        _cleanup_expired_sessions()
        self.assertNotIn("expired-test", SESSIONS)
        self.assertFalse(directory.exists())


if __name__ == "__main__":
    unittest.main()
