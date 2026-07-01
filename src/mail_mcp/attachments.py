"""Attachment download helpers: safe filenames, size guards, download dir."""

from __future__ import annotations

import base64
import re
from pathlib import Path

# Files at or below this size may optionally be returned base64-inline.
INLINE_MAX_BYTES = 256 * 1024

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str, fallback: str = "attachment") -> str:
    """Sanitize a filename to a single safe path component."""
    name = (name or "").strip().replace("\x00", "")
    # Strip any directory components an attacker/sender may have embedded.
    name = Path(name).name
    name = _UNSAFE.sub("_", name).strip("._")
    return name or fallback


def unique_path(directory: Path, filename: str) -> Path:
    """Return a non-colliding path in ``directory`` for ``filename``."""
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    i = 1
    while True:
        candidate = directory / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def write_attachment(directory: Path, filename: str, data: bytes) -> Path:
    """Write bytes to a unique, sanitized path under ``directory``."""
    path = unique_path(directory, safe_filename(filename))
    path.write_bytes(data)
    return path


def maybe_base64(data: bytes, include: bool) -> str | None:
    if include and len(data) <= INLINE_MAX_BYTES:
        return base64.b64encode(data).decode("ascii")
    return None
