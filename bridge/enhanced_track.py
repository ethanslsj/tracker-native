"""Native Tracker adaptive tracking bridge. Writes UTF-8 TSV to stdout."""
from __future__ import annotations

import math
from pathlib import Path
import sys


def main():
    if len(sys.argv) not in (8, 9):
        raise ValueError("Expected backend, video, start, end, step, patch size and search radius.")
    backend, video, start, end, step, patch, radius = sys.argv[1:8]
    source = Path(backend).resolve() / "src"
    if not (source / "tracker_mcp" / "adaptive.py").is_file():
        raise ValueError("Backend must contain src/tracker_mcp/adaptive.py.")
    sys.path.insert(0, str(source))
    from tracker_mcp.adaptive import track_adaptive

    anchors = []
    for line in sys.stdin:
        frame, x, y = line.rstrip("\n").split("\t")
        anchors.append({"track": "native", "frame": int(frame), "x_px": float(x), "y_px": float(y)})
    if sys.argv[8:] == ['rotor']:
        from tracker_mcp.rotor import track_rotor
        result = track_rotor(video, anchors, int(start), int(end), int(step))
    else:
        result = track_adaptive(video, anchors, int(start), int(end), int(step), int(patch), int(radius))
    if result.get("decode_failed_at_frame") is not None:
        raise ValueError("Video decoding stopped at frame " + str(result["decode_failed_at_frame"]) + ". Preview was discarded.")
    for row in result["rows"]:
        x, y = row["x_px"], row["y_px"]
        if x is not None and not math.isfinite(x) or y is not None and not math.isfinite(y):
            raise ValueError("Tracker returned non-finite coordinates.")
        reason = str(row.get("reason", "")).replace("\t", " ").replace("\n", " ")
        print("\t".join((str(row["frame"]), "" if x is None else str(x),
                         "" if y is None else str(y), row["status"], reason)))


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as error:
        print("ERROR\t" + str(error).replace("\n", " ").replace("\t", " "))
        raise SystemExit(1)
