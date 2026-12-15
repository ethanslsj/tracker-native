import copy
import math
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from tracker_mcp.native import build_trk
from tracker_mcp.project import inspect_project, read_project_points


class NativeExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "工程.trk"
        self.info = {"fps": 25.0, "frame_count": 100, "width_px": 640, "height_px": 480}
        self.rows = [
            {"track": "球 & <甲>", "frame": 4, "t_s": 0.16, "x_px": 14, "y_px": 12, "status": "anchor"},
            {"track": "球 & <甲>", "frame": 8, "t_s": 0.32, "x_px": 18, "y_px": 8, "status": "tracked"},
            {"track": "乙", "frame": 9, "t_s": 0.36, "x_px": 32, "y_px": 24, "status": "review"},
        ]
        self.calibration = {"unit": "厘米", "keyframes": [
            {"frame": 0, "xorigin_px": 10, "yorigin_px": 20, "angle_deg": 0, "pixels_per_unit": 2}
        ]}

    def write(self, video="视频 & 球.mp4", rows=None, calibration=None):
        blob = build_trk(video, self.info, self.rows if rows is None else rows, calibration)
        self.assertIsInstance(blob, bytes)
        self.path.write_bytes(blob)
        return inspect_project(self.path)

    def test_native_project_round_trip_keeps_tracks_frame_slots_and_video_name(self):
        result = self.write()
        self.assertEqual(result["tracker_version"], "6.3.5")
        self.assertEqual(result["video_reference"], "视频 & 球.mp4")
        self.assertEqual(result["track_count"], 2)
        self.assertEqual([track["name"] for track in result["tracks"]], ["球 & <甲>", "乙"])
        self.assertEqual(result["tracks"][0]["stored_pixel_marks"], 2)
        self.assertEqual(result["clip"]["stepcount"], 100)
        self.assertEqual(result["saved_frame_duration_ms"], 40)
        points = read_project_points(self.path, 0)["rows"]
        self.assertEqual([point["video_frame"] for point in points], [4, 8])
        self.assertEqual([point["x_px"] for point in points], [14, 18])
        self.assertEqual(read_project_points(self.path, 1)["rows"][0]["video_frame"], 9)

    def test_fixed_calibration_round_trip_matches_world_coordinates(self):
        result = self.write(calibration=self.calibration)
        self.assertEqual(result["world_coordinate_calibration"]["unit"], "厘米")
        point = read_project_points(self.path, 0, world_coordinates=True)["rows"][0]
        self.assertAlmostEqual(point["x_world"], 2)
        self.assertAlmostEqual(point["y_world"], 4)
        self.calibration["keyframes"][0]["angle_deg"] = 90
        self.write(calibration=self.calibration)
        point = read_project_points(self.path, 0, world_coordinates=True)["rows"][0]
        self.assertAlmostEqual(point["x_world"], 4)
        self.assertAlmostEqual(point["y_world"], -2)

    def test_unmeasured_scale_uses_pixels(self):
        result = self.write()
        self.assertEqual(result["world_coordinate_calibration"]["unit"], "px")
        self.assertEqual(result["world_coordinate_calibration"]["pixels_per_world_unit"], [1, 1])

    def test_relative_and_absolute_video_paths_are_preserved(self):
        for video, expected in ((r"..\视频\落球.mp4", "../视频/落球.mp4"),
                                (r"D:\视频\落球.mp4", "D:/视频/落球.mp4")):
            with self.subTest(video=video):
                self.assertEqual(self.write(video=video)["video_reference"], expected)

    def test_lost_missing_and_nonfinite_points_are_omitted(self):
        rows = self.rows + [
            {**self.rows[0], "frame": 5, "status": "lost"},
            {**self.rows[0], "frame": 6, "x_px": None},
            {**self.rows[0], "frame": 7, "y_px": math.nan},
            {**self.rows[0], "frame": 8, "x_px": math.inf},
        ]
        self.assertEqual(self.write(rows=rows)["tracks"][0]["stored_pixel_marks"], 2)

    def test_csv_numeric_strings_are_accepted(self):
        rows = [{key: str(value) for key, value in row.items()} for row in self.rows]
        self.assertEqual(self.write(rows=rows)["track_count"], 2)

    def test_invalid_timing_frames_duplicates_and_empty_points_are_rejected(self):
        for rows in ([], [{**self.rows[0], "status": "lost"}],
                     [{**self.rows[0], "frame": -1}], [{**self.rows[0], "frame": 1.5}],
                     [{**self.rows[0], "frame": 100}], [{**self.rows[0], "t_s": 0.5}],
                     self.rows + [{**self.rows[0], "x_px": 99}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                build_trk("video.mp4", self.info, rows)

    def test_missing_metadata_and_illegal_xml_are_rejected(self):
        for key, value in (("fps", None), ("fps", 0), ("fps", math.nan),
                           ("frame_count", 0), ("width_px", 0), ("height_px", -1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                build_trk("video.mp4", {**self.info, key: value}, self.rows)
        for video in ("", "a\x00.mp4"):
            with self.subTest(video=video), self.assertRaises(ValueError):
                build_trk(video, self.info, self.rows)
        with self.assertRaises(ValueError):
            build_trk("video.mp4", self.info, [{**self.rows[0], "track": "a\x01"}])

    def test_dynamic_calibration_is_rejected_and_identical_keys_are_fixed(self):
        model = copy.deepcopy(self.calibration)
        model["keyframes"].append({**model["keyframes"][0], "frame": 20})
        self.assertTrue(self.write(calibration=model)["world_coordinate_calibration"]["available"])
        model["keyframes"][1]["pixels_per_unit"] = 3
        with self.assertRaisesRegex(ValueError, "fixed calibration"):
            build_trk("video.mp4", self.info, self.rows, model)

    def test_osp_array_classes_and_collection_are_declared(self):
        blob = build_trk("video & 球.mp4", self.info, self.rows)
        # Official OSP string loading preserves entity text literally.
        self.assertIn("<![CDATA[video & 球.mp4]]>", blob.decode("utf-8"))
        self.assertIn("<![CDATA[球 & <甲>]]>", blob.decode("utf-8"))
        root = ET.fromstring(blob)
        tracks = root.find("./property[@name='tracks']")
        self.assertEqual(tracks.get("class"), "java.util.ArrayList")
        data = tracks.find("./property/object/property[@name='framedata']")
        self.assertEqual(data.get("class"), "[Lorg.opensourcephysics.cabrillo.tracker.PointMass$FrameData;")

    def test_tracker_cdata_terminator_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "CDATA terminator"):
            build_trk("a]]>.mp4", self.info, self.rows)


if __name__ == "__main__":
    unittest.main()
