from __future__ import annotations

import asyncio
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from .access import _roots, _within, input_file, output_file
from .core import analyze_motion, fit_motion, read_table
from .calibration import analyze_calibrated_rows, make_keyframe, validate_calibration
from .live import request as live_request
from .project import inspect_project, list_project_tabs, read_project_points
from .video import metadata, open_video, preview, read_frame, read_tracks, review_frames, track_points, track_templates, write_tracks

mcp = FastMCP("tracker-video-analysis")
VIDEO_EXTENSIONS = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")
DATA_EXTENSIONS = (".trk", ".trz", ".txt", ".csv", ".tsv")


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


@mcp.prompt(name="tracker_video_point_workflow", description="Guide an AI through selecting, tracking, reviewing, and analyzing a physical point in a local video.")
def tracker_video_point_workflow(target: str, analysis_goal: str = "Describe the motion and estimate its kinematics.") -> str:
    return (
        f"Help measure {target!r} in a local Tracker physics video. Goal: {analysis_goal}\n\n"
        "Use list_tracker_roots and list_tracker_files to locate authorized files. Inspect the video and preview early, middle and late frames. "
        "Identify the same physical point (e.g. the ball's center) throughout the clip. Convert preview positions to source pixels "
        "using preview_to_source (x right, y down). Report ambiguous identity or occlusion.\n"
        "Test a short segment with track_video_adaptive. Supply anchors as objects with track, frame, x_px, y_px. "
        "For two dark arms with a moving circular hub use track_video_rotor with a hub [x, y] and anchors on the same rigid body. "
        "Include all tracks on start_frame and at the end. Add anchors every 3–5 frames for fast motion. Check single-anchor results for background drift. Use a fresh output_csv path for each run. "
        "Check quality counts and decode failures. Use review_video_track_frames for representative samples and each track's review_frames "
        "(up to six per call). Correct drift, occlusion or cuts and rerun. Local appearance can drift to a different object.\n"
        "Use analyze_tracker_csv on a named track. Verify timestamps, units and axes. Supply measured calibration keyframes "
        "or a known planar rectangle for perspective correction. Use calibrate_tracker_camera for lens calibration when available. "
        "Report exclusions, uncertainty assumptions and 95% intervals. Fit quality alone cannot establish a physical law. "
        "Use export_tracker_trk for a new Tracker project referencing the original video and source-pixel marks."
    )


@mcp.tool()
async def get_tracker_live_state() -> dict[str, Any]:
    """Read the active enhanced Tracker desktop tab, clip bounds, selected track and user tracks.

    Includes unsaved state. Use its tab_id and track IDs for subsequent live calls.
    """
    return await asyncio.to_thread(live_request, "state")


@mcp.tool()
async def read_tracker_live_track(tab_id: str, track_id: int, start_step: int = 0,
                                  limit: int = 250) -> dict[str, Any]:
    """Read live PointMass positions in Tracker image pixels and world coordinates.

    Use IDs from get_tracker_live_state. Each page spans 1–500 zero-based clip steps.
    Missing positions are omitted. Continue at next_step until null. Time is in seconds.
    """
    return await asyncio.to_thread(live_request, "track", tab_id, track_id, start_step, limit)


@mcp.tool()
async def seek_tracker_live_frame(tab_id: str, frame: int) -> dict[str, Any]:
    """Pause Tracker and seek to a zero-based video frame included in the active clip.

    Use tab_id from get_tracker_live_state. Frame must equal start_frame + step * step_size.
    """
    return await asyncio.to_thread(live_request, "seek", tab_id, frame)


@mcp.tool()
async def select_tracker_live_track(tab_id: str, track_id: int) -> dict[str, Any]:
    """Select a user track in the active Tracker tab using IDs from get_tracker_live_state."""
    return await asyncio.to_thread(live_request, "select", tab_id, track_id)


@mcp.tool()
def list_tracker_roots() -> dict[str, Any]:
    """Return the configured Tracker folders available for local input and new outputs."""
    return {"roots": [str(root) for root in _roots()]}


@mcp.tool()
def list_tracker_files(path: str, offset: int = 0, limit: int = 100) -> dict[str, Any]:
    """Page through one allowed folder's subfolders, videos, calibration images, projects and tables."""
    if offset < 0 or not 1 <= limit <= 250:
        raise ValueError("Use a nonnegative offset and a limit from 1 to 250.")
    roots = _roots()
    folder = Path(path).expanduser().resolve(strict=True)
    if not _within(folder, roots):
        raise PermissionError("Folder is outside TRACKER_MCP_ALLOWED_ROOTS.")
    if not folder.is_dir():
        raise ValueError("Choose a folder from list_tracker_roots or list_tracker_files.")
    entries = []
    for entry in folder.iterdir():
        try:
            resolved = entry.resolve(strict=True)
            if not _within(resolved, roots):
                continue
            if resolved.is_dir():
                kind = "folder"
            elif resolved.is_file() and resolved.suffix.casefold() in VIDEO_EXTENSIONS + IMAGE_EXTENSIONS + DATA_EXTENSIONS:
                kind = "file"
            else:
                continue
        except (OSError, RuntimeError):
            continue  # A broken link or disappearing entry should not hide other files.
        entries.append({"name": entry.name, "path": str(resolved), "type": kind})
    entries.sort(key=lambda entry: (entry["type"] != "folder", entry["name"].casefold(), entry["name"]))
    return {"path": str(folder), "total": len(entries), "offset": offset, "entries": entries[offset:offset + limit],
            "next_offset": offset + limit if offset + limit < len(entries) else None}


@mcp.tool()
def inspect_tracker_project(path: str, tab_member: str = "") -> str:
    """Inspect .trk XML or .trz archive metadata and list PointMass tracks and stored pixel marks."""
    return _json(inspect_project(input_file(path, (".trk", ".trz")), tab_member or None))


@mcp.tool()
def list_tracker_project_tabs(path: str) -> str:
    """List Tracker .trk tabs inside a .trz archive so the desired tab can be selected explicitly."""
    return _json(list_project_tabs(input_file(path, (".trk", ".trz"))))


@mcp.tool()
def read_tracker_project_points(path: str, track_index: int, start_frame: int = 0, limit: int = 250, tab_member: str = "", world_coordinates: bool = False) -> str:
    """Read Tracker PointMass marks as video pixels and, when calibrated, optionally as world coordinates."""
    return _json(read_project_points(input_file(path, (".trk", ".trz")), track_index, start_frame, limit, tab_member or None, world_coordinates))


@mcp.tool()
def read_tracker_table(path: str, delimiter: str = "auto", limit: int = 250, offset: int = 0, decimal_comma: bool = False) -> str:
    """Read and paginate Tracker .txt/.csv/.tsv exports, with UTF-8, UTF-16 and GB18030 support."""
    return _json(read_table(input_file(path, (".txt", ".csv", ".tsv")), delimiter, limit, offset, decimal_comma))


@mcp.tool()
def analyze_tracker_motion(path: str, time_column: str, x_column: str, y_column: str = "", track_name: str = "", delimiter: str = "auto", decimal_comma: bool = False) -> str:
    """Calculate sampled velocity, acceleration, speed and displacement from measured columns."""
    return _json(analyze_motion(input_file(path, (".txt", ".csv", ".tsv")), time_column, x_column, y_column or None, delimiter, decimal_comma, track_name))


@mcp.tool()
def fit_tracker_motion(path: str, time_column: str, x_column: str, y_column: str = "", track_name: str = "", degree: int = 2, delimiter: str = "auto", decimal_comma: bool = False) -> str:
    """Fit degree 1–3 position polynomials; includes residuals, RMSE and conditional coefficient errors."""
    return _json(fit_motion(input_file(path, (".txt", ".csv", ".tsv")), time_column, x_column, y_column or None, degree, delimiter, decimal_comma, track_name))


@mcp.tool()
def inspect_video(path: str) -> str:
    """Inspect local video dimensions, nominal FPS, frame count and duration."""
    path = input_file(path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    with open_video(path) as (cv2, video):
        return _json({"file": str(Path(path).expanduser().resolve()), **metadata(cv2, video)})


@mcp.tool(structured_output=False)
def preview_video_frames(path: str, frame_indices: list[int]) -> list[Any]:
    """Show up to six numbered video frames to the model for semantic point selection."""
    if not 1 <= len(frame_indices) <= 6 or len(set(frame_indices)) != len(frame_indices):
        raise ValueError("Provide 1–6 distinct frame indices.")
    results: list[Image | str] = []
    path = input_file(path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    with open_video(path) as (cv2, video):
        info = metadata(cv2, video)
        for index in frame_indices:
            if info["frame_count"] and index >= info["frame_count"]:
                raise ValueError(f"Frame {index} is outside this video.")
            frame = read_frame(cv2, video, index)
            content, dims = preview(cv2, frame)
            results.extend([_json({"frame_index": index, **dims, "coordinate_instruction": "Report target locations in the source_size coordinate system, not resized preview coordinates."}), Image(data=content, format="jpeg")])
    return results


@mcp.tool(structured_output=False)
def suggest_video_points(path: str, frame_index: int, max_points: int = 40, quality_level: float = .01, min_distance_px: float = 12) -> list[Any]:
    """Annotate Shi-Tomasi corner candidates; this texture heuristic does not recognize object identity."""
    if not 1 <= max_points <= 200 or not 0 < quality_level <= 1 or not 1 <= min_distance_px <= 1000:
        raise ValueError("Use max_points 1–200, quality_level (0,1], and min_distance_px 1–1000.")
    path = input_file(path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    import cv2
    with open_video(path) as (cv2, video):
        frame = read_frame(cv2, video, frame_index)
        corners = cv2.goodFeaturesToTrack(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), maxCorners=max_points, qualityLevel=quality_level, minDistance=min_distance_px, blockSize=7)
        points = [] if corners is None else [(float(p[0][0]), float(p[0][1])) for p in corners]
        content, dims = preview(cv2, frame, [(str(i + 1), x, y, (0, 220, 255)) for i, (x, y) in enumerate(points)])
        result = {"frame_index": frame_index, **dims, "candidates": [{"id": i + 1, "x_px": round(x, 3), "y_px": round(y, 3)} for i, (x, y) in enumerate(points)], "warning": "These are image corners, not semantic object detections. Choose the physical point by visual inspection."}
        return [_json(result), Image(data=content, format="jpeg")]


@mcp.tool()
def track_video_points(path: str, anchors_json: str, start_frame: int, end_frame: int, frame_step: int = 1, fb_threshold_px: float = 1.5, lk_threshold: float = 25.0, output_csv: str = "") -> str:
    """Track 1–24 named points between user/AI-selected anchors with forward-backward error and review flags."""
    try:
        anchors = json.loads(anchors_json)
        if not isinstance(anchors, list) or not all(isinstance(item, dict) for item in anchors):
            raise ValueError("Expected a JSON array of anchor objects.")
    except json.JSONDecodeError as exc:
        raise ValueError("anchors_json must be a JSON array.") from exc
    path = input_file(path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    result = track_points(path, anchors, start_frame, end_frame, frame_step, fb_threshold_px, lk_threshold)
    csv_path = None
    if output_csv:
        csv_path = write_tracks(output_file(output_csv, ".csv"), result["rows"])
    rows = result["rows"]
    shown = rows[:3000]
    result["returned_row_count"] = len(shown)
    result["omitted_row_count"] = len(rows) - len(shown)
    result["rows"] = shown
    result["output_csv"] = csv_path
    result["quality_legend"] = {"anchor": "user/AI supplied point, not algorithmically verified", "tracked": "below chosen optical-flow error thresholds", "review": "ambiguous; inspect this mark", "lost": "track failed; add a new anchor to resume"}
    result["limitation"] = "Local texture tracking is not semantic identity tracking. Review occlusion, blur, similar nearby objects, cuts, reflections, and all high-error intervals."
    return _json(result)


def _track_summary(rows: list[dict]) -> dict:
    # Prioritize transitions so that a single long occlusion cannot fill the review list.
    transitions, flagged = [], []
    previous = None
    for row in rows:
        status = row["status"]
        if status in ("lost", "review"):
            flagged.append(row["frame"])
            if status != previous:
                transitions.append(row["frame"])
        elif previous in ("lost", "review") or row.get("reason") == "reacquired":
            transitions.append(row["frame"])
        previous = status
    candidates = list(dict.fromkeys(transitions + flagged))
    if len(transitions) > 6:
        candidates = [transitions[round(i * (len(transitions) - 1) / 5)] for i in range(6)]
    return {
        "quality_counts": dict(Counter(row["status"] for row in rows)),
        "reason_counts": dict(Counter(row["reason"] for row in rows if row.get("reason"))),
        "review_frames": sorted(candidates[:6]),
        "sample_frames": sorted({rows[index]["frame"] for index in (0, len(rows) // 2, -1)}),
    }


@mcp.tool()
def track_video_adaptive(path: str, anchors: list[dict], start_frame: int, end_frame: int,
                         frame_step: int = 1, patch_size: int = 31, search_radius: int = 80,
                         output_csv: str = "") -> dict[str, Any]:
    """Track source-pixel points with adaptive matching and reacquisition after occlusion.

    Supply {track, frame, x_px, y_px} for every track at start_frame and optional corrections.
    Use odd patch_size 7–151. The response includes up to 100 rows and per-track review_frames.
    Supply a fresh output_csv for the full series and review_video_track_frames overlays.
    """
    from .adaptive import track_adaptive

    video_path = input_file(path, VIDEO_EXTENSIONS)
    destination = output_file(output_csv, ".csv") if output_csv else None
    result = track_adaptive(video_path, anchors, start_frame, end_frame, frame_step, patch_size, search_radius)
    return _tracking_response(result, destination)


@mcp.tool()
def track_video_rotor(path: str, anchors: list[dict], start_frame: int, end_frame: int,
                      frame_step: int = 1, hub: list[float] | None = None, output_csv: str = '') -> dict[str, Any]:
    """Track points on one dark two-ended rod with a round moving hub on a lighter background.

    Each anchor has track, frame, x_px and y_px. Start near the hub or specify its approximate
    [x, y] in source pixels. Both arms must remain visible. After loss supply fresh anchors
    for all points to restore end identity. Use up to 20000 frames and a new CSV path.
    """
    from .rotor import track_rotor

    video_path = input_file(path, VIDEO_EXTENSIONS)
    destination = output_file(output_csv, '.csv') if output_csv else None
    return _tracking_response(track_rotor(video_path, anchors, start_frame, end_frame, frame_step, hub), destination)


def _tracking_response(result, destination):
    rows = result["rows"]
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["track"]].append(row)
    return {
        **result,
        "quality_counts": dict(Counter(row["status"] for row in rows)),
        "tracks": {name: _track_summary(samples) for name, samples in grouped.items()},
        "row_count": len(rows), "returned_row_count": min(len(rows), 100),
        "omitted_row_count": max(len(rows) - 100, 0), "rows": rows[:100],
        "output_csv": write_tracks(destination, rows) if destination else None,
    }


@mcp.tool()
def create_tracker_calibration_keyframe(frame: int, origin_x_px: float, origin_y_px: float,
                                        scale_start_x_px: float, scale_start_y_px: float,
                                        scale_end_x_px: float, scale_end_y_px: float,
                                        known_length: float, unit: str) -> str:
    """Create one frame calibration from an origin, a known-length image segment, and its unit."""
    return _json(make_keyframe(frame, (origin_x_px, origin_y_px), (scale_start_x_px, scale_start_y_px),
                               (scale_end_x_px, scale_end_y_px), known_length, unit))


@mcp.tool()
def analyze_tracker_uncertainty(rows_json: str, calibration_json: str, pixel_sigma_px: float = .5,
                                origin_sigma_px: float = 0, scale_relative_sigma: float = 0,
                                angle_sigma_deg: float = 0, fps_relative_sigma: float = 0,
                                degree: int = 2, draws: int = 500) -> str:
    """Propagate point, calibration and FPS uncertainty through calibrated position, velocity, acceleration and fits."""
    try:
        rows, calibration = json.loads(rows_json), json.loads(calibration_json)
    except json.JSONDecodeError as exc:
        raise ValueError("rows_json and calibration_json must be valid JSON.") from exc
    if not isinstance(rows, list):
        raise ValueError("rows_json must be a JSON array of trajectory rows.")
    return _json(analyze_calibrated_rows(rows, validate_calibration(calibration), pixel_sigma_px=pixel_sigma_px,
                                         origin_sigma_px=origin_sigma_px, scale_relative_sigma=scale_relative_sigma,
                                         angle_sigma_deg=angle_sigma_deg, fps_relative_sigma=fps_relative_sigma,
                                         degree=degree, draws=draws))


@mcp.tool()
def analyze_tracker_csv(csv_path: str, track_name: str, calibration: dict | None = None,
                        geometry: dict | None = None, video_path: str = "", pixel_sigma_px: float = .5,
                        origin_sigma_px: float = 0, scale_relative_sigma: float = 0,
                        angle_sigma_deg: float = 0, fps_relative_sigma: float = 0,
                        degree: int = 2, draws: int = 500, start_frame: int = 0,
                        end_frame: int | None = None, summary_only: bool = False) -> dict[str, Any]:
    """Fit one trajectory CSV track using t_s, excluding lost/review marks. Defaults to px, x right, y up.

    Use calibration={unit, keyframes:[create_tracker_calibration_keyframe results]} or
    geometry={corners:[[x,y], ...], width, height, unit, camera?} for a measured rectangle.
    List source corners top left, top right, bottom right, bottom left. Provide video_path to
    check image dimensions. For geometry, pixel uncertainties refer to the rectified plane.
    Frame bounds are inclusive. Use summary_only for long tracks to return fit statistics
    without the per-frame series. Fit short intervals when motion changes direction repeatedly.
    """
    if calibration is not None and geometry is not None:
        raise ValueError("Choose either calibration or geometry for this track.")
    path = input_file(csv_path, (".csv",))
    rows = [row for row in read_tracks(path) if row["track"] == track_name]
    if not rows:
        raise ValueError(f"Track {track_name!r} not found in trajectory CSV.")
    if start_frame < 0 or (end_frame is not None and end_frame < start_frame):
        raise ValueError("Provide an increasing range of nonnegative frame indices.")
    if start_frame or end_frame is not None:
        rows = [row for row in rows if int(row['frame']) >= start_frame
                and (end_frame is None or int(row['frame']) <= end_frame)]
    info = {}
    if video_path:
        with open_video(input_file(video_path, VIDEO_EXTENSIONS)) as (cv2, video):
            info = metadata(cv2, video)
    if geometry is not None:
        from .geometry import rectify_rows

        rows, calibration = rectify_rows(rows, geometry, info)
    elif calibration is None:
        calibration = {"unit": "px", "keyframes": [{"frame": 0, "xorigin_px": 0, "yorigin_px": 0,
                                                     "angle_deg": 0, "pixels_per_unit": 1}]}
    result = analyze_calibrated_rows(rows, calibration, pixel_sigma_px=pixel_sigma_px,
                                     origin_sigma_px=origin_sigma_px, scale_relative_sigma=scale_relative_sigma,
                                     angle_sigma_deg=angle_sigma_deg, fps_relative_sigma=fps_relative_sigma,
                                     degree=degree, draws=draws)
    if summary_only:
        result = {"first_frame": result["frames"][0], "last_frame": result["frames"][-1],
                  **{key: value for key, value in result.items()
                     if not isinstance(value, list) and key != "uncertainty_95"}}
    return {"track": track_name, "csv_path": path, "rectified": geometry is not None, **result}


@mcp.tool()
def calibrate_tracker_camera(paths: list[str], columns: int, rows: int) -> dict[str, Any]:
    """Fit lens parameters from at least three same-size checkerboard images at different angles.

    Columns and rows count interior corners. Pass the returned camera into geometry.camera.
    """
    from .geometry import calibrate_camera

    return calibrate_camera([input_file(path, IMAGE_EXTENSIONS) for path in paths], columns, rows)


@mcp.tool()
def export_tracker_trk(video_path: str, csv_path: str, output_trk: str,
                       calibration: dict | None = None) -> dict[str, Any]:
    """Create a new Tracker .trk referencing the source video and original CSV pixel marks.

    Optional calibration={unit, keyframes:[create_tracker_calibration_keyframe results]}.
    """
    from .native import build_trk

    video_path = input_file(video_path, VIDEO_EXTENSIONS)
    csv_path = input_file(csv_path, (".csv",))
    destination = Path(output_file(output_trk, ".trk"))
    rows = read_tracks(csv_path)
    with open_video(video_path) as (cv2, video):
        info = metadata(cv2, video)
    try:
        reference = os.path.relpath(video_path, destination.parent)
    except ValueError:  # Windows volumes have no common relative path.
        reference = video_path
    blob = build_trk(reference, info, rows, calibration)
    with destination.open("xb") as stream:
        stream.write(blob)
    return {"output_trk": str(destination), "video_path": video_path, "size_bytes": len(blob)}


@mcp.tool()
def open_tracker_review_app(host: str = "127.0.0.1", port: int = 0) -> str:
    """Start the local interactive Tracker Motion Lab review app on loopback and return its URL."""
    from .webapp import serve as serve_review_app

    server = serve_review_app(host, port)
    return _json({"url": f"http://{host}:{server.server_port}/", "host": host, "port": server.server_port,
                  "local_only": True, "note": "Uploaded files are stored in a local temporary session and deleted when closed or after 12 hours."})


@mcp.tool()
def track_video_regions(path: str, anchors_json: str, start_frame: int, end_frame: int, frame_step: int = 1, min_score: float = .72, adaptation: float = 0.0, output_csv: str = "") -> str:
    """Track up to 12 user-selected rectangular image patches by normalized template matching; add anchors to reacquire."""
    try:
        anchors = json.loads(anchors_json)
        if not isinstance(anchors, list) or not all(isinstance(item, dict) for item in anchors):
            raise ValueError("Expected a JSON array of region-anchor objects.")
    except json.JSONDecodeError as exc:
        raise ValueError("anchors_json must be a JSON array.") from exc
    from .video import track_templates
    path = input_file(path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    result = track_templates(path, anchors, start_frame, end_frame, frame_step, min_score, adaptation)
    if output_csv:
        result["output_csv"] = write_tracks(output_file(output_csv, ".csv"), result["rows"])
    rows = result["rows"]
    result["returned_row_count"] = min(3000, len(rows))
    result["omitted_row_count"] = max(0, len(rows) - 3000)
    result["rows"] = rows[:3000]
    result["quality_legend"] = {"anchor": "manually selected region", "tracked": "template similarity above threshold", "review": "similarity was low; inspect frame", "lost": "track could not continue; add a new anchor"}
    return _json(result)


@mcp.tool(structured_output=False)
def review_video_track_frames(video_path: str, csv_path: str, track_name: str, frame_indices: list[int]) -> list[Any]:
    """Overlay a named CSV track on up to six source frames for visual review."""
    if not track_name.strip() or len(track_name) > 80:
        raise ValueError("Choose a nonempty track name of at most 80 characters.")
    if not 1 <= len(frame_indices) <= 6 or any(type(index) is not int for index in frame_indices) or len(set(frame_indices)) != len(frame_indices):
        raise ValueError("Provide 1–6 distinct integer frame indices.")
    video_path = input_file(video_path, (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"))
    csv_path = input_file(csv_path, (".csv",))
    rows = read_tracks(csv_path)
    frames = review_frames(video_path, rows, track_name, frame_indices)
    response: list[Image | str] = []
    for frame_no, row, dims, content in frames:
        response.append(_json({"frame_index": frame_no, "track": track_name, "sample": row, **dims,
                               "legend": "Yellow cross: sample on this frame; green crosses: nearby samples. Coordinates are source pixels."}))
        response.append(Image(data=content, format="jpeg"))
    return response


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

