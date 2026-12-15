from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

from .video import metadata, preview

_LOCK = threading.RLock()
_CAPTURES: OrderedDict[Path, dict] = OrderedDict()
_PREVIEWS: OrderedDict[tuple[Path, int], bytes] = OrderedDict()
_PREVIEW_BYTES = 0
_MAX_PREVIEW_BYTES = 32 * 1024 * 1024
_MAX_CAPTURES = 3


def _cv2():
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("Install the package with the [video] extra to use video tools.") from exc
    return cv2


def _codec(cv2, capture) -> str | None:
    value = int(capture.get(cv2.CAP_PROP_FOURCC))
    codec = "".join(chr((value >> (8 * index)) & 0xFF) for index in range(4)).strip(chr(0) + " ")
    return codec or None


def _inspect(path: Path) -> tuple[dict, bool, str | None]:
    cv2 = _cv2()
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            return {}, False, None
        info = metadata(cv2, capture)
        codec = _codec(cv2, capture)
        ok, frame = capture.read()
        return info, bool(ok and frame is not None and frame.size), codec
    finally:
        capture.release()


def _make_transcode(source: Path, expected: dict) -> Path:
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise ValueError("OpenCV could not decode the first frame and ffmpeg is unavailable for conversion.")

    # yuv444p keeps odd source dimensions intact. Even dimensions use the more
    # widely supported yuv420p representation. passthrough retains source PTS.
    width = int(expected.get("width_px", 0) or 0)
    height = int(expected.get("height_px", 0) or 0)
    pixel_format = "yuv420p" if width % 2 == 0 and height % 2 == 0 else "yuv444p"
    handle = tempfile.NamedTemporaryFile(
        prefix="tracker-compatible-", suffix=".mp4", dir=source.parent, delete=False
    )
    output = Path(handle.name)
    handle.close()
    output.unlink()
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "0",
        "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "20", "-pix_fmt", pixel_format, "-movflags", "+faststart", str(output),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=900, check=False)
        if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            detail = result.stderr.strip()[-1000:] or "ffmpeg produced no output"
            raise ValueError(f"ffmpeg could not convert this video: {detail}")
        return output
    except Exception:
        output.unlink(missing_ok=True)
        raise


def prepare_video(path: Path) -> tuple[Path, dict]:
    """Validate an uploaded video and convert only when OpenCV cannot decode it."""
    source = Path(path).expanduser().resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select a local video file.")

    original_info, readable, codec = _inspect(source)
    if readable:
        return source, {**original_info, "codec": codec, "warnings": []}

    warnings = ["OpenCV could not decode the original file's first frame."]
    converted = _make_transcode(source, original_info)
    converted_info, converted_readable, converted_codec = _inspect(converted)
    if not converted_readable:
        converted.unlink(missing_ok=True)
        raise ValueError("ffmpeg converted the file, but OpenCV still could not decode its first frame.")

    source_width = int(original_info.get("width_px", 0) or 0)
    source_height = int(original_info.get("height_px", 0) or 0)
    if source_width and source_height and (
        converted_info.get("width_px") != source_width or converted_info.get("height_px") != source_height
    ):
        converted.unlink(missing_ok=True)
        raise ValueError("Video conversion changed the source dimensions, so it cannot be used safely for tracking.")

    warnings.append("Converted with ffmpeg to H.264 while retaining the source frame dimensions and presentation timestamps.")
    if not source_width or not source_height:
        warnings.append("The original dimensions were unavailable from OpenCV, so dimension preservation could not be independently checked.")
    return converted, {**converted_info, "codec": converted_codec, "warnings": warnings}


def _drop_capture(path: Path) -> None:
    entry = _CAPTURES.pop(path, None)
    if entry is not None:
        entry["capture"].release()


def _remove_preview(key: tuple[Path, int]) -> None:
    global _PREVIEW_BYTES
    content = _PREVIEWS.pop(key, None)
    if content is not None:
        _PREVIEW_BYTES -= len(content)


def _open_capture(cv2, path: Path) -> dict:
    existing = _CAPTURES.pop(path, None)
    if existing is not None:
        _CAPTURES[path] = existing
        return existing

    while len(_CAPTURES) >= _MAX_CAPTURES:
        oldest, entry = _CAPTURES.popitem(last=False)
        entry["capture"].release()
        for key in tuple(_PREVIEWS):
            if key[0] == oldest:
                _remove_preview(key)

    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise ValueError("OpenCV could not open this video; check the file and codec.")
    entry = {"capture": capture, "next_frame": 0}
    _CAPTURES[path] = entry
    return entry


def get_preview(path: Path, frame_no: int) -> bytes:
    """Return a downscaled JPEG, reusing open decoders for nearby frame requests."""
    if type(frame_no) is not int or frame_no < 0:
        raise ValueError("Frame index must be zero or greater.")
    file_path = Path(path).expanduser().resolve(strict=True)
    if not file_path.is_file():
        raise ValueError("Select a local video file.")
    key = (file_path, frame_no)
    with _LOCK:
        cached = _PREVIEWS.pop(key, None)
        if cached is not None:
            _PREVIEWS[key] = cached
            return cached

        cv2 = _cv2()
        entry = _open_capture(cv2, file_path)
        capture = entry["capture"]
        if entry["next_frame"] != frame_no:
            if not capture.set(cv2.CAP_PROP_POS_FRAMES, frame_no):
                raise ValueError(f"Could not seek to frame {frame_no}.")
        ok, frame = capture.read()
        if not ok or frame is None:
            _drop_capture(file_path)
            raise ValueError(f"Could not decode frame {frame_no}.")
        entry["next_frame"] = frame_no + 1
        content, _ = preview(cv2, frame)
        if len(content) <= _MAX_PREVIEW_BYTES:
            global _PREVIEW_BYTES
            _PREVIEWS[key] = content
            _PREVIEW_BYTES += len(content)
            while _PREVIEW_BYTES > _MAX_PREVIEW_BYTES and _PREVIEWS:
                _remove_preview(next(iter(_PREVIEWS)))
        return content


def release_preview(path: Path) -> None:
    """Close a video's decoder and discard its cached JPEGs safely."""
    file_path = Path(path).expanduser().resolve()
    with _LOCK:
        _drop_capture(file_path)
        for key in tuple(_PREVIEWS):
            if key[0] == file_path:
                _remove_preview(key)
