"""Admin CLI.  Run from the repo root with PYTHONPATH=.:backend

    python -m backend.server.manage create-user alice@example.com --admin
    python -m backend.server.manage list-users
    python -m backend.server.manage set-password alice@example.com
    python -m backend.server.manage deactivate alice@example.com
"""
from __future__ import annotations

import argparse
import getpass
import sys
import time

from sqlalchemy import select, update

from . import auth, db


def _pw(prompt: str = "Password: ") -> str:
    a = getpass.getpass(prompt)
    if a != getpass.getpass("Repeat: "):
        sys.exit("Passwords differ.")
    return a


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="manage")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("email")
    c.add_argument("--username", help="3-32 chars; defaults to the e-mail prefix")
    c.add_argument("--name", default="")
    c.add_argument("--admin", action="store_true")
    c.add_argument("--password", help="avoid: visible in shell history; prompts if omitted")
    sub.add_parser("list-users")
    s = sub.add_parser("set-password")
    s.add_argument("email")
    d = sub.add_parser("deactivate")
    d.add_argument("email")
    a = ap.parse_args(argv)

    db.init_db()
    if a.cmd == "create-user":
        pw = a.password or _pw()
        u = auth.create_user(a.email, pw, a.name, role="admin" if a.admin else "user", username=a.username)
        print("created", u["username"], u["email"], u["role"], u["id"])
    elif a.cmd == "list-users":
        with db.begin() as con:
            for r in con.execute(select(db.users).order_by(db.users.c.created_at)).mappings():
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"]))
                print(f"{(r['username'] or '-'):<18} {r['email']:<32} {r['role']:<6} {'active' if r['is_active'] else 'DISABLED':<8} {when}  {r['id']}")
    elif a.cmd == "set-password":
        with db.begin() as con:
            res = con.execute(
                update(db.users).where(db.users.c.email == a.email.lower()).values(password_hash=auth.hash_password(_pw()))
            )
        print("updated" if res.rowcount else "no such user")
    elif a.cmd == "deactivate":
        with db.begin() as con:
            res = con.execute(update(db.users).where(db.users.c.email == a.email.lower()).values(is_active=False))
        print("deactivated" if res.rowcount else "no such user")


if __name__ == "__main__":
    main()
