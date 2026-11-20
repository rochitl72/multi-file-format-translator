"""Per-user folder hierarchy on disk.

::

    <INPUT_ROOT> /users/<username>-<first 8 chars of user id>/1) input/    original uploads
    <OUTPUT_ROOT>/users/<username>-<first 8 chars of user id>/2) output/   translated files (one sub-folder per job)
    <LOG_ROOT>   /users/<username>-<first 8 chars of user id>/3) log/      per-job logs + execution_log.jsonl

By default the three roots are all ``STORAGE_ROOT``; set ``INPUT_ROOT``, ``OUTPUT_ROOT`` and
``LOG_ROOT`` (``db/dbconfig.env``) to route each kind to its own disk or share.

The folder name is chosen once, at registration, from the validated username
plus a slice of the immutable user id (so it is readable *and* unique) and is
stored in ``users.folder``; it never changes afterwards. Every path that reaches disk goes through
:func:`resolve`, which refuses anything that escapes its root. The database stores
paths relative to the root of their kind, so moving a root never needs a database change.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

from sqlalchemy import select, update

from . import db
from .db import INPUT_ROOT, LOG_ROOT, OUTPUT_ROOT, STORAGE_ROOT

log = logging.getLogger("bhashini.storage")

USERS_DIR = STORAGE_ROOT / "users"
INPUT_NAME = "1) input"
OUTPUT_NAME = "2) output"
LOG_NAME = "3) log"


USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,30}[a-z0-9_-]$")  # 3-32 chars, safe as a folder name
_folder_cache: dict[str, str] = {}


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.match(name))


def folder_name(username: str, user_id: str) -> str:
    return f"{username}-{user_id[:8]}"


def suggest_username(email: str, taken: set[str]) -> str:
    """Derive a valid, unused username from an e-mail's local part."""
    base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0].lower()).strip("._-") or "user"
    base = (base + "xx")[:28] if len(base) < 3 else base[:28]
    cand, n = base, 1
    while cand in taken or not valid_username(cand):
        n += 1
        cand = f"{base}{n}"
    return cand


def folder_for(user_id: str) -> str:
    f = _folder_cache.get(user_id)
    if f:
        return f
    with db.begin() as con:
        f = con.execute(select(db.users.c.folder).where(db.users.c.id == user_id)).scalar()
    f = f or user_id  # legacy rows not yet migrated
    _folder_cache[user_id] = f
    return f


def user_root(user_id: str) -> Path:
    return resolve(f"users/{folder_for(user_id)}")


def migrate_user_folders() -> int:
    """Give pre-username accounts a username + readable folder (idempotent).

    Renames ``users/<uuid>`` to ``users/<username>-<id8>`` and rewrites the
    relative paths stored on that user's jobs. Returns how many were migrated.
    """
    with db.begin() as con:
        rows = list(con.execute(select(db.users.c.id, db.users.c.email, db.users.c.username, db.users.c.folder)).mappings())
    taken = {r["username"] for r in rows if r["username"]}
    done = 0
    for r in rows:
        if r["username"] and r["folder"]:
            continue
        uid = r["id"]
        uname = r["username"] or suggest_username(r["email"], taken)
        taken.add(uname)
        folder = folder_name(uname, uid)
        try:
            for root in {STORAGE_ROOT, INPUT_ROOT, OUTPUT_ROOT, LOG_ROOT}:
                old, new = root / "users" / uid, root / "users" / folder
                if old.exists() and not new.exists():
                    old.rename(new)
        except OSError:
            log.exception("could not rename the folders of user %s; leaving it unmigrated", uid)
            continue
        with db.begin() as con:
            con.execute(update(db.users).where(db.users.c.id == uid).values(username=uname, folder=folder))
            old_prefix, new_prefix = f"users/{uid}/", f"users/{folder}/"
            for j in con.execute(
                select(db.jobs.c.id, db.jobs.c.input_path, db.jobs.c.output_path).where(db.jobs.c.user_id == uid)
            ).mappings():
                vals = {
                    k: new_prefix + j[k][len(old_prefix):]
                    for k in ("input_path", "output_path")
                    if j[k] and j[k].startswith(old_prefix)
                }
                if vals:
                    con.execute(update(db.jobs).where(db.jobs.c.id == j["id"]).values(**vals))
        done += 1
    _folder_cache.clear()
    return done


def _roots() -> dict[str, Path]:
    """Kind-folder name -> root it lives under (module globals, so tests can re-route them)."""
    return {INPUT_NAME: INPUT_ROOT, OUTPUT_NAME: OUTPUT_ROOT, LOG_NAME: LOG_ROOT}


def _root_for(parts: tuple[str, ...]) -> Path:
    if len(parts) >= 3 and parts[0] == "users":
        return _roots().get(parts[2], STORAGE_ROOT)
    return STORAGE_ROOT


def user_dirs(user_id: str) -> dict[str, Path]:
    """Create (idempotently) and return the three sub-folders for a user."""
    folder = folder_for(user_id)
    dirs = {
        "input": INPUT_ROOT / "users" / folder / INPUT_NAME,
        "output": OUTPUT_ROOT / "users" / folder / OUTPUT_NAME,
        "log": LOG_ROOT / "users" / folder / LOG_NAME,
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(d, 0o750)
        except OSError:
            pass
    return dirs


def resolve(rel: str | os.PathLike) -> Path:
    """Resolve a stored relative path under the root of its kind; raise if it would leave it."""
    base = _root_for(Path(rel).parts).resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        raise ValueError("path escapes storage root")
    return p


def to_rel(path: str | os.PathLike) -> str:
    """Absolute path under one of the roots -> relative string for the database."""
    p = Path(path).resolve()
    for root in (INPUT_ROOT, OUTPUT_ROOT, LOG_ROOT, STORAGE_ROOT):
        base = root.resolve()
        if base in p.parents:
            rel = p.relative_to(base)
            if _root_for(rel.parts).resolve() == base:
                return rel.as_posix()
    raise ValueError("path is outside storage root")


def append_execution_log(user_id: str, record: dict) -> None:
    """One JSON line per finished job in the user's own ``3) log/execution_log.jsonl``."""
    log_dir = user_dirs(user_id)["log"]
    record = {"ts": time.time(), **record}
    with (log_dir / "execution_log.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
