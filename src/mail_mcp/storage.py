"""Filesystem layout and secure read/write for config, secrets, tokens, downloads.

Token/secret paths must resolve identically regardless of which client (Claude Code
or Codex CLI) launched the server, so resolution depends only on MAIL_MCP_HOME (or a
fixed default) — never on the current working directory.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def home_dir() -> Path:
    """Resolve the mail-mcp home directory.

    Order: $MAIL_MCP_HOME, else ~/.config/mail-mcp. Never uses cwd.
    """
    base = os.environ.get("MAIL_MCP_HOME")
    if base:
        path = Path(base).expanduser()
    else:
        path = Path.home() / ".config" / "mail-mcp"
    return path.resolve()


class Storage:
    """Owns all on-disk locations and enforces 0600 perms on sensitive files."""

    def __init__(self, base: Path | None = None) -> None:
        self.base = base.resolve() if base else home_dir()

    # --- directory accessors -------------------------------------------------
    @property
    def config_file(self) -> Path:
        return self.base / "config.toml"

    @property
    def secrets_dir(self) -> Path:
        return self.base / "secrets"

    @property
    def tokens_dir(self) -> Path:
        return self.base / "tokens"

    @property
    def downloads_dir(self) -> Path:
        return self.base / "downloads"

    def token_file(self, nickname: str) -> Path:
        return self.tokens_dir / f"{nickname}.json"

    def resolve_secret(self, ref: str) -> Path:
        """Resolve a secret reference from config.

        Absolute paths are used as-is; relative paths are taken relative to the
        home dir (so ``secrets/gmail_client_secret.json`` works).
        """
        p = Path(ref).expanduser()
        return p if p.is_absolute() else (self.base / p)

    # --- setup ---------------------------------------------------------------
    def ensure_dirs(self) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        for d in (self.secrets_dir, self.tokens_dir, self.downloads_dir):
            d.mkdir(parents=True, exist_ok=True)
        # Tighten perms on the sensitive dirs (best-effort; ignored on non-POSIX).
        for d in (self.secrets_dir, self.tokens_dir):
            try:
                d.chmod(0o700)
            except OSError:
                pass

    # --- secure JSON I/O -----------------------------------------------------
    def read_json(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def write_json(self, path: Path, data: dict[str, Any] | str) -> None:
        """Write JSON (or a pre-serialized string) with 0600 permissions."""
        path.parent.mkdir(parents=True, exist_ok=True)
        text = data if isinstance(data, str) else json.dumps(data, indent=2)
        # Create with restrictive perms from the start.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
        finally:
            try:
                path.chmod(0o600)
            except OSError:
                pass
