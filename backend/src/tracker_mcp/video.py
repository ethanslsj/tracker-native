from __future__ import annotations

import csv
import math
from contextlib import contextmanager
from pathlib import Path

FIELDS = ("track", "frame", "t_s", "x_px", "y_px", "status", "fb_error_px", "lk_error", "reason")

@contextmanager
def open_video(path):
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("Install the package with the [video] extra to use video tools.") from exc
    file_path = Path(path).expanduser().resolve(strict=True)
    if not file_path.is_file():
        raise ValueError("Select a local video file.")
    video = cv2.VideoCapture(str(file_path))
    try:
        if not video.isOpened():
            raise ValueError("OpenCV could not open this video; check the file and codec.")
        yield cv2, video
    finally:
        video.release()

def metadata(cv2, video):
    fps = float(video.get(cv2.CAP_PROP_FPS))
    count = max(0, int(video.get(cv2.CAP_PROP_FRAME_COUNT)))
    fps = fps if math.isfinite(fps) and fps > 0 else None
    return {"fps": fps, "frame_count": count, "width_px": int(video.get(cv2.CAP_PROP_FRAME_WIDTH)), "height_px": int(video.get(cv2.CAP_PROP_FRAME_HEIGHT)), "nominal_duration_s": count / fps if count and fps else None}

def read_frame(cv2, video, index):
    if index < 0:
        raise ValueError("Frame index must be zero or greater.")
    if int(video.get(cv2.CAP_PROP_POS_FRAMES)) != index and not video.set(cv2.CAP_PROP_POS_FRAMES, index):
        raise ValueError(f"Could not seek to frame {index}.")
    ok, frame = video.read()
    if not ok:
        raise ValueError(f"Could not decode frame {index}.")
    actual = int(video.get(cv2.CAP_PROP_POS_FRAMES)) - 1
    if actual >= 0 and actual != index:
        raise ValueError(f"Video backend reported frame {actual} after requesting {index}.")
    return frame

def preview(cv2, frame, annotations=()):
    height, width = frame.shape[:2]
    factor = min(1, 1080 / width, 760 / height)
    if factor < 1:
        frame = cv2.resize(frame, (max(1, round(width * factor)), max(1, round(height * factor))), interpolation=cv2.INTER_AREA)
    else:
        frame = frame.copy()
    shown_h, shown_w = frame.shape[:2]
    for label, x, y, color in annotations:
        px, py = round(x * shown_w / width), round(y * shown_h / height)
        cv2.drawMarker(frame, (px, py), color, cv2.MARKER_CROSS, 15, 2)
        location = (max(0, min(shown_w - 38, px + 9)), max(12, py - 9))
        cv2.putText(frame, label, location, cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, label, location, cv2.FONT_HERSHEY_SIMPLEX, .45, color, 1, cv2.LINE_AA)
    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("Could not encode video preview.")
    return encoded.tobytes(), {"source_size": [width, height], "preview_size": [shown_w, shown_h], "preview_to_source": [width / shown_w, height / shown_h]}

def _anchors(anchors, start_frame, end_frame, template=False):
    frames, names = {}, set()
    max_tracks = 12 if template else 24
    if not 1 <= len(anchors) <= max_tracks * (end_frame - start_frame + 1):
        raise ValueError(f"Provide 1–{max_tracks} tracks.")
    fields = ("x_px", "y_px", "width_px", "height_px") if template else ("x_px", "y_px")
    for anchor in anchors:
        try:
            name, frame = str(anchor["track"]).strip(), anchor["frame"]
            values = tuple(float(anchor[field]) for field in fields)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Anchor requires track, integer frame and {', '.join(fields)}.") from exc
        if not name or len(name) > 80 or any(ord(char) < 32 for char in name) or type(frame) is not int or not start_frame <= frame <= end_frame or not all(math.isfinite(value) for value in values):
            raise ValueError("Check the name, frame range and finite coordinates for each anchor.")
        at_frame = frames.setdefault(frame, {})
        if name in at_frame:
            raise ValueError(f"Duplicate anchor for {name!r} on frame {frame}.")
        at_frame[name] = values
        names.add(name)
        if len(names) > max_tracks:
            raise ValueError(f"Provide at most {max_tracks} distinct tracks.")
    if set(names) - set(frames.get(start_frame, {})):
        raise ValueError(f"Provide a starting {'region' if template else 'x/y'} anchor for every track on start_frame.")
    return frames, names

def track_points(path, anchors, start_frame, end_frame, frame_step=1, fb_threshold=1.5, lk_threshold=25.0):
    if not 0 <= start_frame <= end_frame or end_frame - start_frame > 5000 or not 1 <= frame_step <= 100:
        raise ValueError("Use a range of up to 5001 frames and frame_step from 1 to 100.")
    if not all(math.isfinite(value) and value > 0 for value in (fb_threshold, lk_threshold)):
        raise ValueError("Optical-flow thresholds must be positive and finite.")
    anchor_frames, names = _anchors(anchors, start_frame, end_frame)
    import numpy as np
    rows, active = [], {}
    params = dict(winSize=(21, 21), maxLevel=3, criteria=(3, 30, 0.01), minEigThreshold=1e-4)
    with open_video(path) as (cv2, video):
        info = metadata(cv2, video)
        if info["frame_count"] and end_frame >= info["frame_count"]:
            raise ValueError(f"end_frame must be below {info['frame_count']}.")
        previous, decode_failed_at = None, None
        for frame_no in range(start_frame, end_frame + 1):
            try:
                frame = read_frame(cv2, video, frame_no)
            except ValueError:
                if previous is None:
                    raise
                decode_failed_at = frame_no
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape
            corrections = anchor_frames.get(frame_no, {})
            scene_change = previous is not None and float(cv2.absdiff(previous, gray).mean()) >= 45.0
            pending = [name for name in active if name not in corrections]
            current = {}
            if pending:
                old = np.array([active[name] for name in pending], dtype=np.float32).reshape(-1, 1, 2)
                new, status, residuals = cv2.calcOpticalFlowPyrLK(previous, gray, old, None, **params)
                good = [i for i in range(len(pending)) if new is not None and status is not None and status[i, 0] and np.isfinite(new[i]).all() and 0 <= new[i, 0, 0] < width and 0 <= new[i, 0, 1] < height]
                fb_errors = {}
                if good:
                    back, back_status, _ = cv2.calcOpticalFlowPyrLK(gray, previous, new[good], None, **params)
                    if back is not None and back_status is not None:
                        for j, i in enumerate(good):
                            if back_status[j, 0] and np.isfinite(back[j]).all():
                                fb_errors[i] = float(np.linalg.norm(back[j, 0] - old[i, 0]))
                for i, name in enumerate(pending):
                    fb = fb_errors.get(i)
                    lk = float(residuals[i, 0]) if fb is not None and residuals is not None else None
                    lk = lk if lk is not None and math.isfinite(lk) else None
                    if scene_change:
                        current[name] = (None, None, "review", fb, lk, "possible_scene_change")
                    elif fb is None or fb > fb_threshold * 3 or (lk is not None and lk > lk_threshold * 3):
                        reason = "forward_backward_failed" if fb is None else ("forward_backward_error_high" if fb > fb_threshold * 3 else "optical_flow_error_high")
                        current[name] = (None, None, "lost", fb, lk, reason)
                    else:
                        x, y = map(float, new[i, 0])
                        label = "review" if fb > fb_threshold or (lk is not None and lk > lk_threshold) else "tracked"
                        reason = "forward_backward_error_high" if fb > fb_threshold else ("optical_flow_error_high" if lk is not None and lk > lk_threshold else "")
                        current[name] = (x, y, label, fb, lk, reason)
            for name, (x, y) in corrections.items():
                if not (0 <= x < width and 0 <= y < height):
                    raise ValueError(f"Anchor for {name!r} on frame {frame_no} is outside {width}×{height}.")
                current[name] = (x, y, "anchor", None, None, "manual_anchor")
            active = {name: (x, y) for name, (x, y, label, _, _, _) in current.items() if label not in ("lost", "review")}
            t = frame_no / info["fps"] if info["fps"] else None
            for name, (x, y, label, fb, lk, reason) in current.items():
                if label != "tracked" or (frame_no - start_frame) % frame_step == 0 or frame_no == end_frame:
                    rows.append(dict(zip(FIELDS, (name, frame_no, t, x, y, label, fb, lk, reason))))
            previous = gray
    return {**info, "rows": rows, "decode_failed_at_frame": decode_failed_at, "quality_reason_legend": {"manual_anchor": "user supplied correction", "forward_backward_error_high": "round-trip optical flow exceeded review threshold", "optical_flow_error_high": "optical-flow residual exceeded review threshold", "possible_scene_change": "large global frame change; tracking paused until a new anchor", "forward_backward_failed": "round-trip flow could not be verified"}, "time_basis": "frame index / nominal FPS; variable-frame-rate videos need calibrated timestamps", "coordinates": "original video pixels; x right, y down"}

def track_templates(path, anchors, start_frame, end_frame, frame_step=1, min_score=.72, adaptation=0.0):
    if not 0 <= start_frame <= end_frame or end_frame - start_frame > 5000 or not 1 <= frame_step <= 100:
        raise ValueError("Use a range of up to 5001 frames and frame_step from 1 to 100.")
    if not math.isfinite(min_score) or not .1 <= min_score <= .99 or not math.isfinite(adaptation) or not 0 <= adaptation <= .5:
        raise ValueError("Use score 0.1–0.99 and adaptation 0–0.5.")
    anchor_frames, names = _anchors(anchors, start_frame, end_frame, template=True)
    rows, active = [], {}
    decode_failed_at = None
    with open_video(path) as (cv2, video):
        info = metadata(cv2, video)
        if info["frame_count"] and end_frame >= info["frame_count"]:
            raise ValueError(f"end_frame must be below {info['frame_count']}.")
        for frame_no in range(start_frame, end_frame + 1):
            try:
                frame = read_frame(cv2, video, frame_no)
            except ValueError:
                if frame_no == start_frame:
                    raise
                decode_failed_at = frame_no
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape
            current, corrections = {}, anchor_frames.get(frame_no, {})
            for name in names:
                if name in corrections:
                    x, y, rw, rh = corrections[name]
                    if rw < 4 or rh < 4 or x < 0 or y < 0 or x + rw > width or y + rh > height:
                        raise ValueError(f"Region for {name!r} is outside {width}×{height} or smaller than 4 px.")
                    left, top = round(x), round(y)
                    patch = gray[top:top + round(rh), left:left + round(rw)].copy()
                    if float(patch.std()) < 2:
                        raise ValueError("Template texture is too weak. Include a distinct edge or pattern.")
                    current[name] = {"cx": left + patch.shape[1] / 2, "cy": top + patch.shape[0] / 2, "w": patch.shape[1], "h": patch.shape[0], "template": patch, "status": "anchor", "score": None}
                elif name in active:
                    old = active[name]
                    radius = max(old["w"] * 5, old["h"] * 5, 48)
                    left, top = max(0, round(old["cx"] - old["w"] / 2 - radius)), max(0, round(old["cy"] - old["h"] / 2 - radius))
                    right, bottom = min(width, round(old["cx"] + old["w"] / 2 + radius)), min(height, round(old["cy"] + old["h"] / 2 + radius))
                    search, patch = gray[top:bottom, left:right], old["template"]
                    if search.shape[0] < patch.shape[0] or search.shape[1] < patch.shape[1]:
                        current[name] = {**old, "status": "lost", "score": None}
                        continue
                    scores = cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED)
                    _, score, _, where = cv2.minMaxLoc(scores)
                    score = float(score) if math.isfinite(float(score)) else -1.0
                    if score < min_score:
                        current[name] = {**old, "status": "review", "score": score}
                    else:
                        x, y = left + where[0], top + where[1]
                        matched = search[where[1]:where[1] + patch.shape[0], where[0]:where[0] + patch.shape[1]]
                        adapted = cv2.addWeighted(patch, 1 - adaptation, matched, adaptation, 0) if adaptation else patch
                        current[name] = {**old, "cx": x + patch.shape[1] / 2, "cy": y + patch.shape[0] / 2, "template": adapted, "status": "tracked", "score": score}
            active = {name: item for name, item in current.items() if item["status"] != "lost"}
            for name, item in current.items():
                status = item["status"]
                if status != "tracked" or (frame_no - start_frame) % frame_step == 0 or frame_no == end_frame:
                    reason = "template_similarity_low" if status == "review" else ("template_search_failed" if status == "lost" else ("manual_anchor" if status == "anchor" else ""))
                    rows.append(dict(zip(FIELDS, (name, frame_no, frame_no / info["fps"] if info["fps"] else None, item["cx"] if status in ("anchor", "tracked") else None, item["cy"] if status in ("anchor", "tracked") else None, status, None, item["score"], reason))))
    return {**info, "rows": rows, "decode_failed_at_frame": decode_failed_at, "time_basis": "frame index / nominal FPS; variable-frame-rate videos need calibrated timestamps", "coordinates": "original video pixels; x right, y down", "adaptation": adaptation, "warning": "Template correlation can lock onto similar features and adaptation can drift; review low scores, occlusions and scene changes."}

def write_tracks(path, rows):
    path = Path(path).expanduser().resolve()
    if path.suffix.lower() != ".csv":
        raise ValueError("Choose a new .csv output file.")
    with path.open("x", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return str(path)

def read_tracks(path):
    path = Path(path).expanduser().resolve(strict=True)
    if path.suffix.lower() != ".csv" or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Choose a trajectory CSV up to 32 MiB.")
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"track", "frame", "x_px", "y_px", "status"}.issubset(reader.fieldnames or ()):
            raise ValueError("CSV requires track, frame, x_px, y_px and status columns.")
        return list(reader)

def review_frames(path, rows, track_name, frame_indices):
    if not 1 <= len(frame_indices) <= 6 or len(set(frame_indices)) != len(frame_indices):
        raise ValueError("Provide 1–6 distinct frames.")
    selected = [row for row in rows if row["track"] == track_name]
    if not selected:
        raise ValueError(f"Track {track_name!r} not found in trajectory CSV.")
    by_frame = {}
    for row in selected:
        try:
            frame = int(row["frame"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Trajectory CSV contains an invalid frame index.") from exc
        if frame in by_frame:
            raise ValueError(f"Trajectory CSV contains more than one {track_name!r} sample for frame {frame}.")
        by_frame[frame] = row
    for row in selected:
        for field in ("x_px", "y_px"):
            value = row.get(field)
            if value in (None, ""):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Trajectory CSV contains an invalid {field} value.") from exc
            if not math.isfinite(number):
                raise ValueError(f"Trajectory CSV contains a non-finite {field} value.")
    output = []
    with open_video(path) as (cv2, video):
        for frame_no in frame_indices:
            frame = read_frame(cv2, video, frame_no)
            marks, row = [], by_frame.get(frame_no)
            if row and row["x_px"] not in (None, "") and row["y_px"] not in (None, ""):
                marks.append((row.get("status", "sample"), float(row["x_px"]), float(row["y_px"]), (0, 255, 255)))
            neighbors = sorted(selected, key=lambda item: abs(int(item["frame"]) - frame_no))[:3]
            for near in neighbors:
                if near["x_px"] not in (None, "") and near["y_px"] not in (None, "") and int(near["frame"]) != frame_no:
                    marks.append((str(near["frame"]), float(near["x_px"]), float(near["y_px"]), (0, 180, 0)))
            content, dims = preview(cv2, frame, marks)
            output.append((frame_no, row, dims, content))
    return output
