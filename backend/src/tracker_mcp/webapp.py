from __future__ import annotations

import json
import math
import shutil
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .calibration import analyze_calibrated_rows, make_keyframe, transform_points, validate_calibration
from .video import FIELDS, metadata, open_video, track_points
from .media import get_preview, prepare_video, release_preview

ASSETS = Path(__file__).parent
PAGE = (ASSETS / 'review.html').read_text(encoding='utf-8')

EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mpeg", ".mpg"}
SESSIONS: dict[str, Path] = {}
LOCK = threading.Lock()
SESSION_TTL_SECONDS = 12 * 60 * 60
_CLEANER_STARTED = False


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")


def _cleanup_expired_sessions():
    cutoff = time.time() - SESSION_TTL_SECONDS
    expired = []
    with LOCK:
        for session, path in list(SESSIONS.items()):
            try:
                is_expired = path.stat().st_mtime < cutoff
            except OSError:
                is_expired = True
            if is_expired:
                SESSIONS.pop(session, None)
                expired.append(path)
    for path in expired:
        release_preview(path)
        shutil.rmtree(path.parent, ignore_errors=True)


def _session_cleanup_loop():
    while True:
        time.sleep(60)
        _cleanup_expired_sessions()


def project_data(payload):
    from .project import _fixed_calibration, _load, _points, _properties, _tracks, _value, POINT_MASS
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'import.trk'
        path.write_bytes(payload)
        _, _, root = _load(path)
    names = set()
    anchors = []
    for track in _tracks(root):
        if track.get('class') != POINT_MASS:
            continue
        name = _value(_properties(track), 'name') or '质点'
        while name in names:
            name += ' ·'
        names.add(name)
        anchors.extend({'track': name, 'frame': frame, 'x_px': x, 'y_px': y} for frame, x, y in _points(track))
    if not anchors:
        raise ValueError('工程没有可导入的质点标记。')
    model, metadata = _fixed_calibration(root)
    keys = []
    if model and metadata.get('unit'):
        xo, yo, angle, sx, sy = model
        if sx > 0 and math.isclose(sx, sy) and (sx != 1 or metadata['unit'] == 'px'):
            keys.append(dict(frame=0, xorigin_px=xo, yorigin_px=yo, angle_deg=math.degrees(angle),
                             pixels_per_unit=sx, unit=metadata['unit']))
    if model and model[3] == model[4] == 1 and not keys:
        keys.append(dict(frame=0, xorigin_px=model[0], yorigin_px=model[1], angle_deg=math.degrees(model[2]),
                         pixels_per_unit=1, unit='px'))
    return {'anchors': sorted(anchors, key=lambda a: a['frame']), 'keys': keys}


def export_rows(data, path):
    rows = data['rows']
    calibration = data.get('calibration')
    adjusted = rows
    if data.get('geometry'):
        from .geometry import rectify_rows
        with open_video(path) as (cv2, cap):
            adjusted, calibration = rectify_rows(rows, data['geometry'], metadata(cv2, cap))
    if not calibration:
        return FIELDS, rows
    samples = [(row, a) for row, a in zip(rows, adjusted) if a.get('status') in ('anchor','tracked')
               and a.get('x_px') is not None and a.get('y_px') is not None]
    x, y = transform_points([a['x_px'] for _, a in samples], [a['y_px'] for _, a in samples],
                            [a['frame'] for _, a in samples], calibration)
    for (row, _), wx, wy in zip(samples, x, y):
        row.update(x_world=wx, y_world=wy, unit=calibration['unit'])
    return (*FIELDS, 'x_world', 'y_world', 'unit'), rows


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def send_body(self, status, body, content_type="application/json; charset=utf-8", attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(body)

    def read_body(self, limit=2 * 1024 * 1024):
        size = int(self.headers.get("Content-Length", "0"))
        if not 1 <= size <= limit:
            raise ValueError("Request body is empty or exceeds its size limit.")
        return self.rfile.read(size)

    def video_for(self, session):
        with LOCK:
            path = SESSIONS.get(session)
        if path is None or not path.is_file():
            raise ValueError("Upload a video first; this local session has expired.")
        path.touch(exist_ok=True)
        return path

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self.send_body(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if parsed.path in ("/plot.js", "/review.js"):
            return self.send_body(200, (ASSETS / parsed.path[1:]).read_bytes(), "text/javascript; charset=utf-8")
        if parsed.path != "/frame":
            return self.send_body(404, _json({"error": "Not found"}))
        try:
            query = parse_qs(parsed.query)
            path = self.video_for(query["session"][0])
            frame_no = int(query["frame"][0])
            if query.get("full") == ["1"]:
                from .video import read_frame
                with open_video(path) as (cv2, cap):
                    ok, encoded = cv2.imencode(".png", read_frame(cv2, cap, frame_no))
                    if not ok:
                        raise ValueError("当前帧解码失败")
                    return self.send_body(200, encoded.tobytes(), "image/png")
            image = get_preview(path, frame_no)
            self.send_body(200, image, "image/jpeg")
        except Exception as exc:
            self.send_body(400, _json({"error": str(exc)}))

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/project":
                return self.send_body(200, _json(project_data(self.read_body(32 * 1024 ** 2))))
            if parsed.path == "/upload":
                _cleanup_expired_sessions()
                name = parse_qs(parsed.query).get("name", ["video.mp4"])[0]
                extension = Path(name).suffix.lower()
                if extension not in EXTENSIONS:
                    raise ValueError("Choose an MP4, MOV, AVI, MKV, M4V, WEBM or MPEG video.")
                remaining = int(self.headers.get("Content-Length", "0"))
                if not 0 < remaining <= 16 * 1024 ** 3:
                    raise ValueError("视频大小需在 0 到 16 GiB 之间。")
                directory = Path(tempfile.gettempdir()) / "tracker-video-mcp" / uuid.uuid4().hex
                directory.mkdir(parents=True, exist_ok=False)
                video = directory / ("video" + extension)
                try:
                    with video.open('xb') as stream:
                        while remaining:
                            block = self.rfile.read(min(remaining, 1024 ** 2))
                            if not block:
                                raise ValueError("视频上传中断。")
                            stream.write(block)
                            remaining -= len(block)
                    video, info = prepare_video(video)
                except Exception:
                    shutil.rmtree(directory, ignore_errors=True)
                    raise
                session = uuid.uuid4().hex
                with LOCK:
                    SESSIONS[session] = video
                return self.send_body(200, _json({"session": session, "name": Path(name).name, **info}))
            data = json.loads(self.read_body(48 * 1024 ** 2).decode("utf-8"))
            if parsed.path == "/close":
                session = data.get("session", "")
                with LOCK:
                    video_path = SESSIONS.pop(session, None)
                if video_path is not None:
                    release_preview(video_path)
                    shutil.rmtree(video_path.parent, ignore_errors=True)
                return self.send_body(200, _json({"closed": video_path is not None}))
            path = self.video_for(data.get("session", ""))
            if parsed.path == "/track":
                algorithm = track_points
                if data.get("method") == "adaptive":
                    from .adaptive import track_adaptive
                    algorithm = track_adaptive
                result = algorithm(path, data["anchors"], int(data["start"]), int(data["end"]), int(data.get("step", 1)))
                return self.send_body(200, _json(result))
            if parsed.path == "/trk":
                from .native import build_trk
                with open_video(path) as (cv2, cap):
                    info = metadata(cv2, cap)
                name = Path(data["name"]).name
                blob = build_trk(name, info, data["rows"], data.get("calibration"))
                return self.send_body(200, blob, "application/octet-stream", "trajectory.trk")
            if parsed.path == "/calibration":
                result = make_keyframe(int(data["frame"]), tuple(data["origin"]), tuple(data["p1"]),
                                       tuple(data["p2"]), float(data["length"]), data["unit"])
                return self.send_body(200, _json(result))
            if parsed.path == "/analysis":
                rows, calibration = data["rows"], data.get("calibration")
                if data.get("geometry"):
                    from .geometry import rectify_rows
                    with open_video(path) as (cv2, cap):
                        rows, calibration = rectify_rows(rows, data["geometry"], metadata(cv2, cap))
                result = analyze_calibrated_rows(rows, validate_calibration(calibration),
                    pixel_sigma_px=float(data.get("point_sigma", .5)), origin_sigma_px=float(data.get("origin_sigma", 0)),
                    scale_relative_sigma=float(data.get("scale_sigma", 0)), angle_sigma_deg=float(data.get("angle_sigma", 0)),
                    fps_relative_sigma=float(data.get("fps_sigma", 0)), degree=int(data.get("degree", 2)), draws=int(data.get("draws", 500)))
                return self.send_body(200, _json(result))
            if parsed.path == "/export":
                import csv
                import io
                buffer = io.StringIO(newline="")
                fields, rows = export_rows(data, path)
                writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
                return self.send_body(200, buffer.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", "trajectory.csv")
            self.send_body(404, _json({"error": "Not found"}))
        except Exception as exc:
            self.send_body(400, _json({"error": str(exc)}))


def serve(host="127.0.0.1", port=0):
    global _CLEANER_STARTED
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("The review app only binds to loopback addresses.")
    with LOCK:
        if not _CLEANER_STARTED:
            threading.Thread(target=_session_cleanup_loop, daemon=True).start()
            _CLEANER_STARTED = True
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    """Run the review interface without an MCP client."""
    import argparse

    parser = argparse.ArgumentParser(description="Local Tracker video review interface")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = serve(port=args.port)
    if __import__("sys").stdout is not None:
        print(f"Tracker Motion Lab: http://127.0.0.1:{server.server_port}/", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
