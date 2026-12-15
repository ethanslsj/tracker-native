from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

TRACKER = "org.opensourcephysics.cabrillo.tracker."
POINT_MASS = TRACKER + "PointMass"
INDEX = re.compile(r"\[(\d+)\]")
XML_LIMIT = 32 * 1024 * 1024


def _properties(node):
    return {child.get("name"): child for child in node.findall("property")} if node is not None else {}


def _object(prop):
    return prop.find("object") if prop is not None else None


def _value(props, name):
    prop = props.get(name)
    return prop.text if prop is not None else None


def _number(props, name):
    try:
        value = float(_value(props, name))
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def _load(path, tab_member=None):
    file_path = Path(path).expanduser().resolve(strict=True)
    member, raw = None, None
    if file_path.suffix.lower() == ".trz":
        try:
            with zipfile.ZipFile(file_path) as archive:
                candidates = [entry for entry in archive.infolist() if not entry.is_dir() and entry.filename.lower().endswith(".trk")]
                if tab_member:
                    candidates = [entry for entry in candidates if entry.filename == tab_member]
                if len(candidates) != 1:
                    raise ValueError(f"Select one project with tab_member. Candidate tabs: {[entry.filename for entry in candidates]}")
                entry = candidates[0]
                if entry.file_size > XML_LIMIT:
                    raise ValueError("Tracker XML is larger than 32 MiB.")
                member, raw = entry.filename, archive.read(entry)
        except zipfile.BadZipFile as exc:
            raise ValueError("Could not read this .trz archive.") from exc
    elif file_path.suffix.lower() == ".trk":
        if file_path.stat().st_size > XML_LIMIT:
            raise ValueError("Tracker XML is larger than 32 MiB.")
        raw = file_path.read_bytes()
    else:
        raise ValueError("Expected a Tracker .trk or .trz project.")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw.replace(b"\x00", b""), flags=re.I):
        raise ValueError("Tracker XML must not contain a DTD or custom entities.")
    root = ET.fromstring(raw)
    if root.tag != "object" or root.get("class") != TRACKER + "TrackerPanel":
        raise ValueError("The XML is not a TrackerPanel project.")
    return file_path, member, root


def _tracks(root):
    group = _properties(root).get("tracks")
    return [obj for item in group.findall("property") if (obj := _object(item)) is not None] if group is not None else []


def _points(track):
    data = _properties(track).get("framedata")
    points = []
    if data is not None:
        for slot in data.findall("property"):
            match = INDEX.fullmatch(slot.get("name", ""))
            props = _properties(_object(slot))
            try:
                x, y = float(_value(props, "x")), float(_value(props, "y"))
            except (TypeError, ValueError):
                continue
            if match and math.isfinite(x) and math.isfinite(y):
                points.append((int(match[1]), x, y))
    return sorted(points)


def _fixed_calibration(root):
    """Return Tracker's fixed image-to-world transform, or why it is unavailable."""
    props = _properties(root)
    node = _object(props.get("coords"))
    values = _properties(node)
    flags = {name: (_value(values, name) or "false").strip().lower() == "true"
             for name in ("fixedorigin", "fixedangle", "fixedscale")}
    if not all(flags.values()):
        return None, {"available": False, "reason": "World coordinates require fixed origin, angle and scale; this project changes at least one during the clip.", "fixed": flags}
    data = values.get("framedata")
    frame_zero = next((p for p in data.findall("property") if p.get("name") == "[0]"), None) if data is not None else None
    frame_props = _properties(_object(frame_zero))
    try:
        xo, yo, angle = (float(_value(frame_props, key)) for key in ("xorigin", "yorigin", "angle"))
        sx, sy = (float(_value(frame_props, key)) for key in ("xscale", "yscale"))
    except (TypeError, ValueError):
        return None, {"available": False, "reason": "The fixed coordinate calibration is incomplete.", "fixed": flags}
    if not all(math.isfinite(n) for n in (xo, yo, angle, sx, sy)) or sx == 0 or sy == 0:
        return None, {"available": False, "reason": "The fixed coordinate calibration is invalid or singular.", "fixed": flags}
    return (xo, yo, math.radians(angle), sx, sy), {
        "available": True, "fixed": flags, "origin_px": [xo, yo],
        "angle_deg": angle, "pixels_per_world_unit": [sx, sy],
        "unit": _value(props, "length_unit") or None,
        "coordinate_convention": "Tracker image-to-world transform; world y follows the calibrated axes."}


def inspect_project(path: str, tab_member=None) -> dict:
    file_path, member, root = _load(path, tab_member)
    props = _properties(root)
    clip = _properties(_object(props.get("videoclip")))
    video = _properties(_object(clip.get("video")))
    control = _properties(_object(props.get("clipcontrol")))
    _, calibration = _fixed_calibration(root)
    tracks = []
    for index, track in enumerate(_tracks(root)):
        points = _points(track) if track.get("class") == POINT_MASS else []
        tracks.append({"index": index, "name": _value(_properties(track), "name"), "class": track.get("class"),
                       "stored_pixel_marks": len(points), "video_frame_range": [points[0][0], points[-1][0]] if points else None})
    return {"file": str(file_path), "archive_member": member, "tracker_version": _value(props, "semantic_version"),
            "video_reference": _value(_properties(_object(clip.get("video"))), "path"),
            "clip": {name: _number(clip, name) for name in ("video_framecount", "startframe", "stepsize", "stepcount", "starttime")},
            "saved_frame_duration_ms": _number(control, "delta_t") or _number(video, "delta_t"),
            "track_count": len(tracks), "tracks": tracks,
            "coordinate_system": "stored video pixels; x right, y down",
            "world_coordinate_calibration": calibration}


def list_project_tabs(path: str) -> dict:
    file_path = Path(path).expanduser().resolve(strict=True)
    if file_path.suffix.lower() == ".trk":
        return {"file": str(file_path), "tabs": [{"member": None, "project": file_path.name}]}
    if file_path.suffix.lower() != ".trz":
        raise ValueError("Expected a Tracker .trk or .trz project.")
    try:
        with zipfile.ZipFile(file_path) as archive:
            tabs = [{"member": entry.filename, "size_bytes": entry.file_size}
                    for entry in archive.infolist()
                    if not entry.is_dir() and entry.filename.lower().endswith(".trk")]
    except zipfile.BadZipFile as exc:
        raise ValueError("Could not read this .trz archive.") from exc
    return {"file": str(file_path), "tabs": tabs, "tab_count": len(tabs),
            "instruction": "Pass an exact member value as tab_member when inspecting or reading points from a multi-tab archive."}


def read_project_points(path: str, track_index: int, start_frame: int = 0, limit: int = 250, tab_member=None, world_coordinates: bool = False) -> dict:
    file_path, member, root = _load(path, tab_member)
    tracks = _tracks(root)
    if type(track_index) is not int or not 0 <= track_index < len(tracks) or type(start_frame) is not int or start_frame < 0 or type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Check track_index, start_frame >= 0 and 1 <= limit <= 1000.")
    if type(world_coordinates) is not bool:
        raise ValueError("world_coordinates must be true or false.")
    track = tracks[track_index]
    if track.get("class") != POINT_MASS:
        raise ValueError("This tool reads standard Tracker PointMass tracks.")
    clip = _properties(_object(_properties(root).get("videoclip")))
    clip_start = int(_number(clip, "startframe") or 0)
    clip_step = int(_number(clip, "stepsize") or 1)
    if clip_step < 1:
        raise ValueError("Project clip has an invalid step size.")
    points = [point for point in _points(track) if point[0] >= start_frame]
    transform, calibration = _fixed_calibration(root) if world_coordinates else (None, None)
    rows = []
    for frame, x, y in points[:limit]:
        delta = frame - clip_start
        row = {"video_frame": frame, "clip_step_index": delta // clip_step if delta >= 0 and delta % clip_step == 0 else None,
               "x_px": x, "y_px": y}
        if world_coordinates:
            if transform is not None:
                xo, yo, angle, sx, sy = transform
                dx, dy = (x - xo) / sx, (y - yo) / sy
                cosine, sine = math.cos(angle), math.sin(angle)
                row["x_world"] = cosine * dx - sine * dy
                row["y_world"] = -sine * dx - cosine * dy
            else:
                row["x_world"] = row["y_world"] = None
        rows.append(row)
    return {"file": str(file_path), "archive_member": member, "track": _value(_properties(track), "name"),
            "coordinate_system": "stored video pixels; x right, y down", "world_coordinate_calibration": calibration, "rows": rows,
            "next_start_frame": points[limit][0] if len(points) > limit else None}
