"""Write rows to the ``audit_log`` table (the master application log)."""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import insert

from . import db

log = logging.getLogger("backend.audit")


def record(event: str, *, user_id: str | None = None, ip: str | None = None, **detail: Any) -> None:
    """Best-effort: an audit failure must never break the request that caused it."""
    try:
        with db.begin() as con:
            con.execute(
                insert(db.audit_log).values(
                    ts=time.time(), user_id=user_id, event=event, ip=ip, detail=detail or None
                )
            )
    except Exception:
        log.exception("could not write audit event %s", event)
