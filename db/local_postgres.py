"""Run a private PostgreSQL as a normal user (no root, no install, no network port).

Uses the ``pixeltable-pgserver`` pip package, which bundles PostgreSQL 16. The
server listens only on a unix socket inside ``$PGDATA_DIR`` (default
``db/postgres``, mode 0700), so other accounts on a shared machine cannot reach it.

    python db/local_postgres.py start     # create/start, print DATABASE_URL
    python db/local_postgres.py url       # print DATABASE_URL again
    python db/local_postgres.py status
    python db/local_postgres.py backup    # pg_dump to db/backups/
    python db/local_postgres.py stop

Not a replacement for a managed database in real production: it runs only
while the machine and your account are up, and backups are your job.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

DB_NAME = "translator"
DB_DIR = Path(__file__).resolve().parent
PGDATA = Path(os.environ.get("PGDATA_DIR", DB_DIR / "postgres")).expanduser()


def _private_tmp() -> None:
    """The package keeps a lock file in the temp dir; a shared /tmp can clash
    between accounts, so use a private folder in the home directory."""
    tmp = Path(os.environ.get("PG_TMPDIR", Path.home() / ".pg_tmp")).expanduser()
    tmp.mkdir(parents=True, exist_ok=True)
    os.chmod(tmp, 0o700)
    os.environ["TMPDIR"] = str(tmp)
    os.environ.setdefault("XDG_RUNTIME_DIR", str(tmp))


def _server(start: bool = True):
    _private_tmp()
    import pixeltable_pgserver as pg

    PGDATA.mkdir(parents=True, exist_ok=True)
    os.chmod(PGDATA, 0o700)
    return pg.get_server(PGDATA, cleanup_mode=None, start=start)


def _socket_dir(srv) -> str:
    uri = srv.get_uri()  # postgresql://postgres:@/postgres?host=/some/dir
    return uri.split("host=", 1)[1]


def database_url(srv) -> str:
    return f"postgresql+psycopg://postgres:@/{DB_NAME}?host={_socket_dir(srv)}"


def cmd_start() -> None:
    srv = _server()
    out = srv.psql(f"select 1 from pg_database where datname='{DB_NAME}';")
    if "(1 row)" not in out:
        srv.psql(f"create database {DB_NAME};")
        print(f"created database '{DB_NAME}'")
    print("PostgreSQL is running.")
    print("\nUse this in the backend start command:\n")
    print(f"export DATABASE_URL='{database_url(srv)}'")


def cmd_url() -> None:
    print(database_url(_server()))


def _bin() -> Path:
    _private_tmp()
    import pixeltable_pgserver as pg

    return Path(pg.__file__).parent / "pginstall" / "bin"


def _pg_ctl(*args: str) -> "subprocess.CompletedProcess[str]":
    return subprocess.run([str(_bin() / "pg_ctl"), "-D", str(PGDATA), *args], capture_output=True, text=True)


def cmd_status() -> None:
    r = _pg_ctl("status")
    print("running" if r.returncode == 0 else "stopped")


def cmd_stop() -> None:
    r = _pg_ctl("stop", "-m", "fast")
    print("stopped" if r.returncode in (0, 3) else r.stderr.strip() or "could not stop")


def cmd_backup() -> None:
    srv = _server()
    dest = DB_DIR / "backups"
    dest.mkdir(exist_ok=True)
    out = dest / f"{DB_NAME}-{time.strftime('%Y%m%d-%H%M%S')}.sql"
    subprocess.run(
        [str(_bin() / "pg_dump"),
         "-h", _socket_dir(srv), "-U", "postgres", "-f", str(out), DB_NAME],
        check=True,
    )
    print(f"backup written: {out} ({out.stat().st_size // 1024} KB)")


def main() -> None:
    cmds = {"start": cmd_start, "url": cmd_url, "status": cmd_status, "stop": cmd_stop, "backup": cmd_backup}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    cmds[sys.argv[1]]()


if __name__ == "__main__":
    main()
