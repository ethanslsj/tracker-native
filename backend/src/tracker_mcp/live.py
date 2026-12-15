"""Bounded request/reply protocol for the active local Tracker desktop window."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any


_TIMEOUT = 5.0
_OFFLINE = "请启动增强版 Tracker，打开标签页，并在本机 MCP 连接面板中启用连接。"


def _directory() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Tracker-MCP" / "live-v1"


def _active_session() -> Path:
    root = _directory()
    if (root / "disabled").exists():
        raise ConnectionError("Tracker 已关闭本机 MCP 连接。请在 Tracker 中重新启用。")
    sessions = []
    for heartbeat in root.glob("*/ready"):
        session = heartbeat.parent
        if not re.fullmatch("[0-9a-f]{32}", session.name) or session.is_symlink():
            continue
        try:
            if abs(time.time() - heartbeat.stat().st_mtime) < 6:
                sessions.append(((session / "active").stat().st_mtime_ns, session))
        except FileNotFoundError:
            continue  # A closing window may withdraw while the sessions are enumerated.
    if not sessions:
        raise ConnectionError(_OFFLINE)
    return max(sessions)[1]


def request(action: str, tab_id: str = "", *args: int) -> dict[str, Any]:
    """The deadline also applies to queued EDT actions, including after a timeout."""
    if len(args) != {"state": 0, "track": 3, "seek": 1, "select": 1}.get(action):
        raise ValueError("Unknown Tracker action.")
    if action == "state" and tab_id:
        raise ValueError("State queries use the active tab.")
    if action != "state" and not re.fullmatch("[0-9a-f]{32}", tab_id):
        raise ValueError("Use tab_id from get_tracker_live_state.")
    if any(type(arg) is not int or not 0 <= arg <= 2147483647 for arg in args):
        raise ValueError("Use nonnegative integer track IDs, frames and steps.")
    if action == "track" and not 1 <= args[-1] <= 500:
        raise ValueError("Use a limit from 1 to 500 clip steps.")

    directory = _active_session()
    name = uuid.uuid4().hex
    draft = directory / (name + ".tmp")
    command = directory / (name + ".req")
    reply = directory / (name + ".json")
    deadline = time.monotonic() + _TIMEOUT
    expires = int((time.time() + _TIMEOUT) * 1000)
    fields = [str(expires), action]
    if tab_id:
        fields.extend([tab_id, *map(str, args)])
    try:
        with draft.open("x", encoding="ascii") as stream:
            stream.write(" ".join(fields))
        draft.rename(command)
        while time.monotonic() < deadline:
            try:
                with reply.open("rb") as stream:
                    payload = stream.read(2_000_001)
            except FileNotFoundError:
                if not (directory / "ready").exists():
                    raise ConnectionError(_OFFLINE) from None
                time.sleep(0.04)
                continue
            if len(payload) > 2_000_000:
                raise ValueError("Tracker response too large.")
            result = json.loads(payload)
            if "error" in result:
                raise ValueError(result["error"])
            return result
        raise TimeoutError("Tracker 未在规定时间内响应。请检查窗口是否忙碌，并重新读取状态。")
    finally:
        for path in (draft, command, reply):
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                pass  # Tracker is reading the request and will remove it.
