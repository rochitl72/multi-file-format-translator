"""Database layer (SQLAlchemy Core) — PostgreSQL in production, SQLite by default.

Set ``DATABASE_URL`` to switch engines with no code change, e.g.::

    DATABASE_URL=postgresql+psycopg://translator:SECRET@db-host:5432/translator

When unset, a SQLite file ``db/app.sqlite3`` is used so the app runs on a
machine with no database server (dev, or before Postgres exists).

On-disk layout (everything stateful lives under ``db/``)::

    db/postgres/   PostgreSQL data   (db/local_postgres.py)
    db/storage/    users/<username>-<id8>/{1) input, 2) output, 3) log}
    db/backups/    pg_dump files

Tables
------
users      accounts + password hash (argon2id) + role
sessions   server-side login sessions; only a SHA-256 of the cookie token is stored
jobs       translation jobs, each owned by a user, with real progress columns
audit_log  master application log (auth events, job lifecycle) with JSON detail

Timestamps are Unix epoch floats (same convention the jobs table always used).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Connection, Engine

from . import config as _config

_config.load()  # db/dbconfig.env, if present (real environment variables still win)

ROOT = Path(__file__).resolve().parents[2]


def _path_setting(*names: str, default: Path | None = None) -> Path | None:
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            return Path(v).expanduser()
    return default


STORAGE_ROOT = _path_setting("STORAGE_ROOT", "BHASHINI_STORAGE_ROOT", default=ROOT / "db" / "storage")
# Originals, translated files and logs can each be routed to a different disk or share.
INPUT_ROOT = _path_setting("INPUT_ROOT", default=STORAGE_ROOT)
OUTPUT_ROOT = _path_setting("OUTPUT_ROOT", default=STORAGE_ROOT)
LOG_ROOT = _path_setting("LOG_ROOT", default=STORAGE_ROOT)

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4, immutable
    Column("email", String(320), nullable=False, unique=True),  # stored lower-case
    Column("username", String(32), unique=True),  # lower-case; chosen at registration
    Column("folder", String(80), unique=True),  # "<username>-<first 8 of id>", fixed for life
    Column("display_name", String(200), nullable=False, default=""),
    Column("password_hash", Text, nullable=False),
    Column("role", String(16), nullable=False, default="user"),  # 'user' | 'admin'
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_at", Float, nullable=False),
    Column("last_login_at", Float),
)

sessions = Table(
    "sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("last_seen_at", Float, nullable=False),
    Column("ip", String(64)),
    Column("user_agent", String(300)),
    Index("idx_sessions_user", "user_id"),
)

jobs = Table(
    "jobs",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("user_id", String(36), ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
    Column("status", String(16), nullable=False),
    Column("src_lang", String(16), nullable=False),
    Column("tgt_lang", String(16), nullable=False),
    Column("model_size", String(64), nullable=False),
    Column("orig_filename", Text, nullable=False),
    Column("input_path", Text, nullable=False),  # relative to STORAGE_ROOT
    Column("input_hash", String(64)),
    Column("output_path", Text),  # relative to STORAGE_ROOT
    Column("error", Text),
    Column("t_ms", BigInteger),
    Column("pdf_opts_json", Text),
    Column("progress_pct", Float, nullable=False, default=0.0),
    Column("stage", String(32)),
    Column("notice", Text),  # human-readable remark, e.g. source language corrected
    Column("progress_json", Text),  # stage-by-stage snapshot for the UI (see progress.Tracker)
    Index("idx_jobs_user_created", "user_id", "created_at"),
    Index("idx_jobs_dedupe", "user_id", "input_hash", "src_lang", "tgt_lang", "status"),
)

audit_log = Table(
    "audit_log",
    metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True),
    Column("ts", Float, nullable=False),
    Column("user_id", String(36)),  # no FK: keep history if a user is deleted
    Column("event", String(64), nullable=False),
    Column("ip", String(64)),
    Column("detail", JSON),
    Index("idx_audit_ts", "ts"),
    Index("idx_audit_user_ts", "user_id", "ts"),
)

_engine: Engine | None = None


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        # Heroku-style "postgres://" is not understood by SQLAlchemy 2.
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url
    host = os.environ.get("DB_HOST", "").strip()
    if host:
        from urllib.parse import quote, urlencode

        user = quote(os.environ.get("DB_USER", "postgres"), safe="")
        pw = os.environ.get("DB_PASSWORD", "")
        auth = f"{user}:{quote(pw, safe='')}" if pw else user
        name = quote(os.environ.get("DB_NAME", "translator"), safe="")
        query = {"sslmode": os.environ["DB_SSLMODE"]} if os.environ.get("DB_SSLMODE") else {}
        return (
            f"postgresql+psycopg://{auth}@{host}:{os.environ.get('DB_PORT', '5432') or '5432'}/{name}"
            + (f"?{urlencode(query)}" if query else "")
        )
    path = sqlite_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def sqlite_path() -> Path:
    """SQLite fallback file: ``db/app.sqlite3`` (next to ``db/storage``)."""
    override = os.environ.get("BHASHINI_SQLITE_PATH", "").strip()
    return Path(override) if override else STORAGE_ROOT.parent / "app.sqlite3"


def is_sqlite() -> bool:
    return database_url().startswith("sqlite")


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = database_url()
        if url.startswith("sqlite"):
            eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

            @event.listens_for(eng, "connect")
            def _pragmas(dbapi_con, _rec):  # noqa: ANN001
                cur = dbapi_con.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()

            _engine = eng
        else:
            _engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10)
    return _engine


def reset_engine() -> None:
    """Drop the cached engine (tests point DATABASE_URL elsewhere)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def init_db() -> None:
    """Create any missing tables/columns. Safe to call on every start."""
    engine = get_engine()
    metadata.create_all(engine)
    _upgrade_users_table(engine)


def _upgrade_users_table(engine: Engine) -> None:
    """Databases created before a column existed get it added (idempotent)."""
    from sqlalchemy import inspect, text

    wanted = {
        "users": (("username", "VARCHAR(32)", True), ("folder", "VARCHAR(80)", True)),
        "jobs": (("notice", "TEXT", False), ("progress_json", "TEXT", False)),
    }
    insp = inspect(engine)
    with engine.begin() as con:
        for table, cols in wanted.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl, unique in cols:
                if name in have:
                    continue
                con.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                if unique:
                    con.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{table}_{name} ON {table} ({name})"))


@contextmanager
def begin() -> Iterator[Connection]:
    """A connection inside a transaction (commits on success, rolls back on error)."""
    with get_engine().begin() as con:
        yield con
