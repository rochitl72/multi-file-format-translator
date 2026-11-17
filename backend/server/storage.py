"""Per-user folder hierarchy on disk.

::

    <STORAGE_ROOT>/users/<user_uuid>/
        1) input/    original uploads
        2) output/   translated, layout-preserved files (one sub-folder per job)
        3) log/      per-job logs + execution_log.jsonl (that user's sessions only)

Folders are keyed on the immutable user UUID, never on the e-mail or any
client-supplied string. Every path that reaches disk goes through
:func:`resolve`, which refuses anything that escapes ``STORAGE_ROOT``.
The database stores paths *relative* to ``STORAGE_ROOT``.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .db import STORAGE_ROOT

USERS_DIR = STORAGE_ROOT / "users"
INPUT_NAME = "1) input"
OUTPUT_NAME = "2) output"
LOG_NAME = "3) log"


def user_root(user_id: str) -> Path:
    return resolve(f"users/{user_id}")


def user_dirs(user_id: str) -> dict[str, Path]:
    """Create (idempotently) and return the three sub-folders for a user."""
    root = user_root(user_id)
    dirs = {
        "input": root / INPUT_NAME,
        "output": root / OUTPUT_NAME,
        "log": root / LOG_NAME,
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(d, 0o750)
        except OSError:
            pass
    return dirs


def resolve(rel: str | os.PathLike) -> Path:
    """Resolve a STORAGE_ROOT-relative path; raise if it would leave the root."""
    base = STORAGE_ROOT.resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        raise ValueError("path escapes storage root")
    return p


def to_rel(path: str | os.PathLike) -> str:
    """Absolute path under STORAGE_ROOT -> relative string for the database."""
    base = STORAGE_ROOT.resolve()
    p = Path(path).resolve()
    if base not in p.parents:
        raise ValueError("path is outside storage root")
    return p.relative_to(base).as_posix()


def append_execution_log(user_id: str, record: dict) -> None:
    """One JSON line per finished job in the user's own ``3) log/execution_log.jsonl``."""
    log_dir = user_dirs(user_id)["log"]
    record = {"ts": time.time(), **record}
    with (log_dir / "execution_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
