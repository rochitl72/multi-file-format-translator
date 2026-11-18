"""Copy users, jobs and the audit log from the SQLite file into PostgreSQL.

    export DATABASE_URL='postgresql+psycopg://...'      # the NEW database
    PYTHONPATH=.:backend python scripts/sqlite_to_postgres.py [path/to/app.sqlite3]

Safe to re-run: rows that already exist (same id) are skipped. Login sessions
are not copied, so everyone signs in once more. Files on disk are untouched.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, insert, select

from backend.server import db


def main() -> None:
    if not os.environ.get("DATABASE_URL"):
        sys.exit("Set DATABASE_URL to the PostgreSQL URL first.")
    src_path = Path(sys.argv[1]) if len(sys.argv) > 1 else db.STORAGE_ROOT / "app.sqlite3"
    if not src_path.exists():
        sys.exit(f"SQLite file not found: {src_path}")
    src = create_engine(f"sqlite:///{src_path}")
    dst = db.get_engine()
    if dst.dialect.name == "sqlite":
        sys.exit("DATABASE_URL still points at SQLite; refusing to copy a file onto itself.")
    db.init_db()

    with src.connect() as s, dst.begin() as d:
        for table in (db.users, db.jobs):
            have = {r[0] for r in d.execute(select(table.c.id))}
            rows = [dict(r) for r in s.execute(select(table)).mappings() if r["id"] not in have]
            if rows:
                d.execute(insert(table), rows)
            print(f"{table.name}: copied {len(rows)}, already present {len(have)}")
        # audit_log: new ids are assigned by PostgreSQL; skip rows already copied (same ts+event+user).
        seen = {(r[0], r[1], r[2]) for r in d.execute(select(db.audit_log.c.ts, db.audit_log.c.event, db.audit_log.c.user_id))}
        rows = []
        for r in s.execute(select(db.audit_log).order_by(db.audit_log.c.id)).mappings():
            if (r["ts"], r["event"], r["user_id"]) in seen:
                continue
            row = dict(r)
            row.pop("id")
            rows.append(row)
        if rows:
            d.execute(insert(db.audit_log), rows)
        print(f"audit_log: copied {len(rows)}")
    print("done")


if __name__ == "__main__":
    main()
