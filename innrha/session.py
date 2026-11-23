"""Persisted session for the innr cloud.

Logging in with a fresh ``terminalId`` makes innr treat the client as a *new
device* and sends the account owner an email per login. We therefore keep one
terminalId (and the tokens) in a small state file and reuse them, so the cloud
sees a single known device.

State file: ``~/.config/innrha/session.json`` (0600-ish; contains tokens).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

STATE_PATH = Path.home() / ".config" / "innrha" / "session.json"


def _chmod_private(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_state(path: Path | None = None) -> dict:
    target = path or STATE_PATH
    if not target.exists():
        return {}
    try:
        return json.loads(target.read_text())
    except (ValueError, OSError):
        return {}


def save_state(state: dict, path: Path | None = None) -> None:
    target = path or STATE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(state, indent=2))
    _chmod_private(target)


def clear_state(path: Path | None = None) -> None:
    target = path or STATE_PATH
    if target.exists():
        target.unlink()


def get_terminal_id(state: dict | None = None, path: Path | None = None) -> str:
    """Return the persisted terminalId, creating one if needed."""
    state = state if state is not None else load_state(path)
    terminal_id = state.get("terminal_id")
    if not terminal_id:
        from .cloud import generate_terminal_id

        terminal_id = generate_terminal_id()
        state["terminal_id"] = terminal_id
        save_state(state, path)
    return terminal_id


def session_client(config, path: Path | None = None):
    """Build an InnrCloud that reuses the persisted terminalId and tokens.

    Avoids a fresh login (and therefore a 'new device logged in' email) on
    every invocation.
    """
    from .cloud import InnrCloud

    state = load_session(path)
    terminal_id = state.get("terminal_id") or config.terminal_id or get_terminal_id(
        state, path
    )
    cloud = InnrCloud(
        config.innr_username,
        config.innr_password,
        region=config.region,
        terminal_id=terminal_id,
    )
    cloud.access_token = state.get("access_token")
    cloud.refresh_token = state.get("refresh_token")
    cloud.user_id = state.get("user_id")
    return cloud


def ensure_session(cloud, path: Path | None = None) -> None:
    """Log in if needed and persist the session for later runs."""
    if not cloud.access_token:
        cloud.login()
    store_session(
        cloud.terminal_id,
        cloud.access_token or "",
        cloud.refresh_token,
        cloud.user_id,
        path,
    )


def store_session(
    terminal_id: str,
    access_token: str,
    refresh_token: str | None,
    user_id: str | None,
    path: Path | None = None,
) -> None:
    state = load_state(path)
    state.update(
        {
            "terminal_id": terminal_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user_id": user_id,
        }
    )
    save_state(state, path)


def load_session(path: Path | None = None) -> dict:
    return load_state(path)
