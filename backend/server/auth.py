"""Authentication: argon2id passwords, opaque server-side sessions, HttpOnly cookie.

Design notes
------------
* The cookie holds a random 256-bit token; the DB stores only its SHA-256, so a
  leaked database cannot be replayed as live sessions. Logout deletes the row.
* ``SameSite=Lax`` + HttpOnly. Set ``BHASHINI_COOKIE_SECURE=1`` once the app is
  served over HTTPS (browsers drop ``Secure`` cookies on plain http).
* Login failures are throttled per (email, ip) and the same error is returned
  for "no such user" and "wrong password" so accounts cannot be enumerated.
* Open registration is on by default (``BHASHINI_ALLOW_REGISTRATION=0`` turns
  it off; then create accounts with ``python -m backend.server.manage``).
  The first account ever created becomes ``admin``.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import threading
import time
import uuid
from typing import Any, Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy import delete, func, insert, select, update

from . import audit, db, storage

COOKIE_NAME = "bhashini_session"
MIN_PASSWORD_LEN = 10
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_hasher = PasswordHasher()  # argon2id with library defaults
# Verified against when the e-mail is unknown, so timing doesn't reveal it.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def _session_ttl_s() -> float:
    return float(os.environ.get("BHASHINI_SESSION_DAYS", "7")) * 86400


def _cookie_secure() -> bool:
    return os.environ.get("BHASHINI_COOKIE_SECURE", "0") == "1"


def registration_open() -> bool:
    return os.environ.get("BHASHINI_ALLOW_REGISTRATION", "1") != "0"


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    # Behind a reverse proxy set BHASHINI_TRUST_PROXY=1 to honour X-Forwarded-For.
    if os.environ.get("BHASHINI_TRUST_PROXY", "0") == "1":
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


# --------------------------------------------------------------------------
# Login throttle (in-process; fine for one uvicorn worker)
# --------------------------------------------------------------------------
_MAX_FAILS = 5
_LOCK_S = 15 * 60
_fails: dict[tuple[str, str], tuple[int, float]] = {}
_fails_lock = threading.Lock()


def _locked(key: tuple[str, str]) -> bool:
    with _fails_lock:
        n, first = _fails.get(key, (0, 0.0))
        if n >= _MAX_FAILS and time.time() - first < _LOCK_S:
            return True
        if n and time.time() - first >= _LOCK_S:
            _fails.pop(key, None)
    return False


def _note_fail(key: tuple[str, str]) -> None:
    with _fails_lock:
        n, first = _fails.get(key, (0, time.time()))
        _fails[key] = (n + 1, first if n else time.time())


def _clear_fails(key: tuple[str, str]) -> None:
    with _fails_lock:
        _fails.pop(key, None)


def reset_throttle() -> None:
    with _fails_lock:
        _fails.clear()


# --------------------------------------------------------------------------
# Users / sessions
# --------------------------------------------------------------------------
def create_user(
    email: str,
    password: str,
    display_name: str = "",
    role: Optional[str] = None,
    username: Optional[str] = None,
) -> dict[str, Any]:
    email = email.strip().lower()
    username = username.strip().lower() if username else None
    if username is not None and not storage.valid_username(username):
        raise ValueError("Username must be 3-32 characters: letters, digits, dot, underscore or hyphen.")
    if not _EMAIL_RE.match(email) or len(email) > 320:
        raise ValueError("Enter a valid e-mail address.")
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")
    uid = str(uuid.uuid4())
    with db.begin() as con:
        if con.execute(select(db.users.c.id).where(db.users.c.email == email)).first():
            raise ValueError("An account with this e-mail already exists.")
        if username is None:  # CLI / legacy callers: derive one from the e-mail
            taken = {r[0] for r in con.execute(select(db.users.c.username)) if r[0]}
            username = storage.suggest_username(email, taken)
        elif con.execute(select(db.users.c.id).where(db.users.c.username == username)).first():
            raise ValueError("That username is already taken.")
        folder = storage.folder_name(username, uid)
        if role is None:
            n = con.execute(select(func.count()).select_from(db.users)).scalar_one()
            role = "admin" if n == 0 else "user"
        con.execute(
            insert(db.users).values(
                id=uid,
                email=email,
                username=username,
                folder=folder,
                display_name=display_name.strip()[:200],
                password_hash=hash_password(password),
                role=role,
                is_active=True,
                created_at=time.time(),
            )
        )
    storage.user_dirs(uid)  # provision 1) input / 2) output / 3) log immediately
    audit.record("user.created", user_id=uid, email=email, username=username, role=role)
    return {"id": uid, "email": email, "username": username, "display_name": display_name.strip(), "role": role}


def _new_session(user_id: str, request: Request) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db.begin() as con:
        con.execute(
            insert(db.sessions).values(
                token_hash=_token_hash(token),
                user_id=user_id,
                created_at=now,
                expires_at=now + _session_ttl_s(),
                last_seen_at=now,
                ip=client_ip(request),
                user_agent=(request.headers.get("user-agent") or "")[:300],
            )
        )
        con.execute(delete(db.sessions).where(db.sessions.c.expires_at < now))
    return token


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(_session_ttl_s()),
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )


def user_from_request(request: Request) -> Optional[dict[str, Any]]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    now = time.time()
    with db.begin() as con:
        row = con.execute(
            select(db.users, db.sessions.c.expires_at)
            .join(db.sessions, db.sessions.c.user_id == db.users.c.id)
            .where(db.sessions.c.token_hash == _token_hash(token))
        ).mappings().first()
        if row is None or row["expires_at"] < now or not row["is_active"]:
            return None
        con.execute(
            update(db.sessions)
            .where(db.sessions.c.token_hash == _token_hash(token))
            .values(last_seen_at=now)
        )
    return {
        "id": row["id"],
        "email": row["email"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
    }


def require_user(request: Request) -> dict[str, Any]:
    user = user_from_request(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


def require_admin(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(status_code=404, detail="Not found")
    return user


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterBody(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    email: str = Field(..., max_length=320)
    password: str = Field(..., max_length=256)
    display_name: str = Field("", max_length=200)


class LoginBody(BaseModel):
    # Username or e-mail. "email" is still accepted as the key for older clients.
    identifier: str = Field(..., max_length=320, validation_alias=AliasChoices("identifier", "email"))
    password: str = Field(..., max_length=256)


@router.get("/config")
def auth_config():
    return {"registration_open": registration_open(), "min_password_length": MIN_PASSWORD_LEN}


@router.post("/register")
def register(body: RegisterBody, request: Request, response: Response):
    if not registration_open():
        raise HTTPException(status_code=403, detail="Registration is closed. Ask an administrator for an account.")
    try:
        user = create_user(body.email, body.password, body.display_name, username=body.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _set_cookie(response, _new_session(user["id"], request))
    audit.record("auth.login", user_id=user["id"], ip=client_ip(request), via="register")
    return user


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response):
    email = body.identifier.strip().lower()  # may be a username
    ip = client_ip(request)
    key = (email, ip)
    if _locked(key):
        audit.record("auth.locked", ip=ip, email=email)
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.")
    with db.begin() as con:
        row = con.execute(
            select(db.users).where((db.users.c.email == email) | (db.users.c.username == email))
        ).mappings().first()
    stored = row["password_hash"] if row is not None else _DUMMY_HASH
    ok = False
    try:
        _hasher.verify(stored, body.password)
        ok = row is not None and bool(row["is_active"])
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        ok = False
    if not ok:
        _note_fail(key)
        audit.record("auth.failed", ip=ip, email=email)
        raise HTTPException(status_code=401, detail="Incorrect username/e-mail or password.")
    _clear_fails(key)
    if _hasher.check_needs_rehash(row["password_hash"]):
        with db.begin() as con:
            con.execute(update(db.users).where(db.users.c.id == row["id"]).values(password_hash=hash_password(body.password)))
    with db.begin() as con:
        con.execute(update(db.users).where(db.users.c.id == row["id"]).values(last_login_at=time.time()))
    storage.user_dirs(row["id"])
    _set_cookie(response, _new_session(row["id"], request))
    audit.record("auth.login", user_id=row["id"], ip=ip, via="password")
    return {
        "id": row["id"],
        "email": row["email"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
    }


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    user = user_from_request(request)
    if token:
        with db.begin() as con:
            con.execute(delete(db.sessions).where(db.sessions.c.token_hash == _token_hash(token)))
    response.delete_cookie(COOKIE_NAME, path="/")
    if user:
        audit.record("auth.logout", user_id=user["id"], ip=client_ip(request))
    return {"ok": True}


@router.get("/me")
def me(user: dict[str, Any] = Depends(require_user)):
    return user
