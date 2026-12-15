import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from tracker_mcp.media import _inspect, get_preview, prepare_video, release_preview


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.video = self.directory / "sample.avi"
        writer = cv2.VideoWriter(
            str(self.video), cv2.VideoWriter_fourcc(*"MJPG"), 29.97, (640, 360)
        )
        for index in range(8):
            frame = np.full((360, 640, 3), index * 20, dtype=np.uint8)
            cv2.putText(frame, str(index), (80, 180), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
            writer.write(frame)
        writer.release()

    def tearDown(self):
        release_preview(self.video)
        self.temp.cleanup()

    def test_prepare_keeps_original_when_first_frame_decodes(self):
        path, info = prepare_video(self.video)
        self.assertEqual(path, self.video.resolve())
        self.assertEqual(info["width_px"], 640)
        self.assertEqual(info["height_px"], 360)
        self.assertEqual(info["frame_count"], 8)
        self.assertTrue(info["codec"])
        self.assertEqual(info["warnings"], [])

    def test_preview_sequential_cache_and_release(self):
        first = get_preview(self.video, 0)
        second = get_preview(self.video, 1)
        self.assertTrue(first.startswith(bytes((255, 216))))
        self.assertTrue(second.startswith(bytes((255, 216))))
        self.assertEqual(get_preview(self.video, 1), second)
        release_preview(self.video)
        self.assertEqual(get_preview(self.video, 0), first)

    def test_preview_and_release_are_safe_when_called_concurrently(self):
        def use_preview(index):
            return get_preview(self.video, index % 8)

        with ThreadPoolExecutor(max_workers=4) as pool:
            previews = list(pool.map(use_preview, range(12)))
        self.assertTrue(all(content.startswith(bytes((255, 216))) for content in previews))
        release_preview(self.video)

    def test_4k_hevc_keeps_dimensions_and_can_make_preview(self):
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            self.skipTest("ffmpeg is unavailable")
        source = self.directory / "4k-hevc.mp4"
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            "color=c=navy:s=3840x2160:r=24000/1001", "-frames:v", "3", "-an",
            "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "pools=1",
            "-pix_fmt", "yuv420p", str(source),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
        if result.returncode != 0:
            self.skipTest("ffmpeg does not have a usable libx265 encoder")

        inspect_real = _inspect
        original_info, readable, _ = inspect_real(source)
        self.assertTrue(readable)

        def simulate_unsupported_hevc(path):
            if path == source.resolve():
                return original_info, False, "HEVC"
            return inspect_real(path)

        with patch("tracker_mcp.media._inspect", side_effect=simulate_unsupported_hevc):
            prepared, info = prepare_video(source)
        self.assertNotEqual(prepared, source.resolve())
        self.assertEqual(prepared.parent, source.parent)
        self.assertEqual((info["width_px"], info["height_px"]), (3840, 2160))
        self.assertEqual(info["frame_count"], 3)
        self.assertTrue(info["codec"])
        self.assertIsInstance(info["warnings"], list)
        self.assertEqual(len(info["warnings"]), 2)
        content = get_preview(prepared, 0)
        self.assertTrue(content.startswith(bytes((255, 216))))
        image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
        height, width = image.shape[:2]
        self.assertLessEqual(width, 1080)
        self.assertLessEqual(height, 760)
        release_preview(prepared)


if __name__ == "__main__":
    unittest.main()
