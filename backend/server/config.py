"""Deployment settings: ``db/dbconfig.env`` (simple KEY=VALUE lines).

The file is optional. Real environment variables always win over the file, so
a service manager, container or ``export`` can still override any value.
Point ``BHASHINI_DBCONFIG`` at a different file to keep the settings elsewhere.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def config_path() -> Path:
    return Path(os.environ.get("BHASHINI_DBCONFIG") or ROOT / "db" / "dbconfig.env")


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        if key:
            out[key] = val
    return out


def load() -> Path | None:
    """Copy settings from the file into ``os.environ`` (never overriding what is already set)."""
    path = config_path()
    if not path.is_file():
        return None
    for k, v in parse(path.read_text(encoding="utf-8")).items():
        if v != "" and not os.environ.get(k):
            os.environ[k] = v
    return path
