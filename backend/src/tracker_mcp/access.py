from __future__ import annotations

import os
from pathlib import Path


def _roots() -> list[Path]:
    value = os.environ.get("TRACKER_MCP_ALLOWED_ROOTS", "")
    roots = []
    for item in value.split(os.pathsep):
        if item.strip():
            path = Path(item.strip()).expanduser().resolve(strict=True)
            if not path.is_dir():
                raise ValueError(f"Configured Tracker access root is not a directory: {path}")
            roots.append(path)
    if not roots:
        raise PermissionError("Set TRACKER_MCP_ALLOWED_ROOTS to one or more folders that contain the videos and Tracker files you authorize this server to access.")
    return roots


def _within(path: Path, roots: list[Path]) -> bool:
    return any(path == root or root in path.parents for root in roots)


def input_file(value: str, extensions: tuple[str, ...] | None = None) -> str:
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Input must be a local file.")
    if extensions and path.suffix.casefold() not in extensions:
        raise ValueError(f"Use one of these file types: {', '.join(extensions)}.")
    if not _within(path, _roots()):
        raise PermissionError("Input file is outside TRACKER_MCP_ALLOWED_ROOTS.")
    return str(path)


def output_file(value: str, extension: str) -> str:
    path = Path(value).expanduser().resolve()
    if path.suffix.casefold() != extension.casefold():
        raise ValueError(f"Output must use the {extension} extension.")
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {path}")
    parent = path.parent.resolve(strict=True)
    if not _within(parent, _roots()):
        raise PermissionError("Output folder is outside TRACKER_MCP_ALLOWED_ROOTS.")
    return str(parent / path.name)
