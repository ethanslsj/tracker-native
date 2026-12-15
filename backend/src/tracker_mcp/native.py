from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from html import unescape

from .calibration import validate_calibration

TRACKER = "org.opensourcephysics.cabrillo.tracker."
MEDIA = "org.opensourcephysics.media.core."
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _string(value, label):
    if not isinstance(value, str) or not value.strip() or _INVALID_XML.search(value):
        raise ValueError(f"{label} must be nonempty text with valid XML characters.")
    return value


def _number(value, label):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a finite number.") from exc
    if isinstance(value, bool) or not math.isfinite(result):
        raise ValueError(f"{label} must be a finite number.")
    return result


def _integer(value, label):
    number = _number(value, label)
    if number < 0 or not number.is_integer():
        raise ValueError(f"{label} must be a nonnegative integer.")
    return int(number)


def _property(parent, name, kind, value):
    prop = ET.SubElement(parent, "property", name=name, type=kind)
    prop.text = str(value).lower() if isinstance(value, bool) else str(value)
    return prop


def _object(parent, name, class_name):
    prop = ET.SubElement(parent, "property", name=name, type="object")
    return ET.SubElement(prop, "object", {"class": class_name})


def build_trk(video_name: str, info: dict, rows: list[dict], calibration: dict | None = None) -> bytes:
    """Write native Tracker XML with source-frame point slots and nominal FPS.

    The caller chooses a video path relative to the saved .trk, an absolute
    path, or a filename for browser downloads. Lost points and non-finite
    coordinates are omitted. Numeric review points remain available for review.
    Calibration must be fixed. Rows must use frame / nominal FPS timestamps.
    """
    video_name = _string(video_name, "Video reference").replace("\\", "/")
    fps = _number(info.get("fps"), "Video FPS")
    count = _integer(info.get("frame_count"), "Video frame count")
    width = _integer(info.get("width_px"), "Video width")
    height = _integer(info.get("height_px"), "Video height")
    if fps <= 0 or min(count, width, height) <= 0:
        raise ValueError("Video FPS, frame count, width and height must be positive.")
    if not isinstance(rows, list):
        raise ValueError("Tracking rows must be a list.")

    tracks = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each tracking row must be an object.")
        if row.get("status") == "lost":
            continue
        try:
            x = _number(row.get("x_px"), "Point x")
            y = _number(row.get("y_px"), "Point y")
        except ValueError:
            continue
        name = _string(row.get("track"), "Track name")
        frame = _integer(row.get("frame"), "Point frame")
        if frame >= count:
            raise ValueError("Point frame is outside the video frame count.")
        if row.get("t_s") not in (None, ""):
            time = _number(row["t_s"], "Point time")
            if not math.isclose(time, frame / fps, rel_tol=1e-7, abs_tol=1e-6):
                raise ValueError("Point times must match frame / nominal FPS for native export.")
        points = tracks.setdefault(name, {})
        if frame in points and points[frame] != (x, y):
            raise ValueError("Conflicting points share a track name and video frame.")
        points[frame] = (x, y)
    if not tracks:
        raise ValueError("Native export requires at least one valid tracking point.")

    origin_x, origin_y, angle, scale, unit = 0.0, 0.0, 0.0, 1.0, "px"
    if calibration is not None:
        model = validate_calibration(calibration)
        key = model["keyframes"][0]
        fields = ("xorigin_px", "yorigin_px", "angle_deg", "pixels_per_unit")
        if any(any(item[field] != key[field] for field in fields) for item in model["keyframes"][1:]):
            raise ValueError("Native export currently requires a fixed calibration.")
        origin_x, origin_y, angle, scale = (key[field] for field in fields)
        unit = _string(model["unit"], "Calibration unit")

    root = ET.Element("object", {"class": TRACKER + "TrackerPanel"})
    for name, kind, value in (("semantic_version", "string", "6.3.5"),
                              ("width", "double", float(width)), ("height", "double", float(height)),
                              ("magnification", "double", -1.0), ("hide_description", "boolean", True)):
        _property(root, name, kind, value)
    clip = _object(root, "videoclip", MEDIA + "VideoClip")
    video = _object(clip, "video", "org.opensourcephysics.media.xuggle.XuggleVideo")
    _property(video, "path", "string", video_name)
    duration_ms = 1000.0 / fps
    for name, kind, value in (("video_framecount", "int", count), ("startframe", "int", 0),
                              ("stepsize", "int", 1), ("stepcount", "int", count),
                              ("starttime", "double", 0.0), ("readout", "string", "frame"),
                              ("playallsteps", "boolean", True)):
        _property(clip, name, kind, value)
    control = _object(root, "clipcontrol", MEDIA + "StepperClipControl")
    for name, kind, value in (("rate", "double", 1.0), ("delta_t", "double", duration_ms),
                              ("frame", "int", min(min(points) for points in tracks.values()))):
        _property(control, name, kind, value)
    coords = _object(root, "coords", MEDIA + "ImageCoordSystem")
    for name in ("fixedorigin", "fixedangle", "fixedscale"):
        _property(coords, name, "boolean", True)
    _property(coords, "locked", "boolean", False)
    data = ET.SubElement(coords, "property", name="framedata", type="array",
                         attrib={"class": "[L" + MEDIA + "ImageCoordSystem$FrameData;"})
    frame_data = _object(data, "[0]", MEDIA + "ImageCoordSystem$FrameData")
    for name, value in (("xorigin", origin_x), ("yorigin", origin_y), ("angle", angle),
                        ("xscale", scale), ("yscale", scale)):
        _property(frame_data, name, "double", value)
    _property(root, "length_unit", "string", unit)
    _property(root, "mass_unit", "string", "kg")
    _property(root, "units_visible", "boolean", True)
    collection = ET.SubElement(root, "property", name="tracks", type="collection",
                               attrib={"class": "java.util.ArrayList"})
    for name, points in tracks.items():
        track = _object(collection, "item", TRACKER + "PointMass")
        for label, kind, value in (("mass", "double", 1.0), ("name", "string", name),
                                  ("footprint", "string", "Footprint.Diamond"),
                                  ("visible", "boolean", True), ("trail", "boolean", True)):
            _property(track, label, kind, value)
        data = ET.SubElement(track, "property", name="framedata", type="array",
                             attrib={"class": "[L" + TRACKER + "PointMass$FrameData;"})
        for frame, (x, y) in sorted(points.items()):
            point = _object(data, f"[{frame}]", TRACKER + "PointMass$FrameData")
            _property(point, "x", "double", x)
            _property(point, "y", "double", y)
    ET.indent(root, space="    ")
    xml = ET.tostring(root, encoding="unicode")
    # OSP reads string properties literally, so XML entity escaping would
    # alter video filenames and track names. Its writer uses CDATA instead.
    def cdata(match):
        value = unescape(match.group(2))
        if "]]>" in value:
            raise ValueError("Tracker string properties cannot contain the CDATA terminator ']]>'.")
        return match.group(1) + "<![CDATA[" + value + "]]>" + match.group(3)
    xml = re.sub(r'(<property name="[^"]+" type="string">)(.*?)(</property>)', cdata, xml, flags=re.S)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + xml).encode("utf-8")
