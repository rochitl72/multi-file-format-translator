"""Real progress reporting from the translation pipeline.

The pipeline runs on a worker thread and the Translator is a shared singleton,
so the callback travels in a ``ContextVar`` (copied into the worker thread)
instead of being stored on either object.

``report(stage, done, total)`` is cheap and a no-op when nobody is listening
(CLI, tests, the synchronous JSON endpoint). Stages and the share of the
overall bar each one owns:

    extract    0 – 15 %   reading the file (OCR runs here for scanned PDFs)
    translate 15 – 85 %   one tick per model input, so it tracks real work
    rebuild   85 – 98 %   writing the output file (PDF layout fitting etc.)
    done      100 %
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Iterator, Optional

ProgressCallback = Callable[[str, int, int], None]

_cb: ContextVar[Optional[ProgressCallback]] = ContextVar("bhashini_progress_cb", default=None)

NoticeCallback = Callable[[str], None]

_notice_cb: ContextVar[Optional[NoticeCallback]] = ContextVar("bhashini_notice_cb", default=None)

STAGE_RANGES: dict[str, tuple[float, float]] = {
    "extract": (0.0, 15.0),
    "translate": (15.0, 85.0),
    "rebuild": (85.0, 98.0),
    "done": (100.0, 100.0),
}


def report(stage: str, done: int, total: int) -> None:
    cb = _cb.get()
    if cb is not None:
        cb(stage, done, total)
    t = _tracker.get()
    if t is not None and stage in t.stages:
        t.tick(stage, done, total)


def notice(text: str) -> None:
    """A short human-readable remark about this run (e.g. "source language corrected")."""
    cb = _notice_cb.get()
    if cb is not None:
        cb(text)
    t = _tracker.get()
    if t is not None:
        t.add_notice(text)


@contextmanager
def listen(callback: ProgressCallback, on_notice: Optional[NoticeCallback] = None) -> Iterator[None]:
    token = _cb.set(callback)
    ntoken = _notice_cb.set(on_notice)
    try:
        yield
    finally:
        _cb.reset(token)
        _notice_cb.reset(ntoken)


def percent(stage: str, done: int, total: int) -> float:
    lo, hi = STAGE_RANGES.get(stage, (0.0, 0.0))
    if total <= 0:
        return lo
    return lo + (hi - lo) * max(0.0, min(1.0, done / total))


# ---------------------------------------------------------------------------
# Stage tracker: the job's visible processes (what the UI draws as segments)
# ---------------------------------------------------------------------------
STAGES: list[tuple[str, str]] = [
    ("queued", "Queued"),
    ("analyse", "Analyse file"),
    ("language", "Language check"),
    ("ocr", "OCR"),
    ("extract", "Extract text"),
    ("translate", "Translate"),
    ("rebuild", "Rebuild layout"),
    ("save", "Optimise and save"),
]
# Share of the bar each stage owns. Skipped stages drop out and the rest are
# renormalised, so the bar always spans exactly the work this job needs.
WEIGHTS: dict[str, float] = {
    "queued": 3, "analyse": 5, "language": 3, "ocr": 25,
    "extract": 8, "translate": 40, "rebuild": 14, "save": 2,
}
PENDING, ACTIVE, DONE, SKIPPED, FAILED = "pending", "active", "done", "skipped", "failed"


class Tracker:
    """State of every stage of one job. Cheap, single-threaded (the worker thread)."""

    def __init__(self, on_change: Optional[Callable[["Tracker"], None]] = None) -> None:
        self.on_change = on_change
        self.stages: dict[str, dict[str, Any]] = {
            k: {"key": k, "label": label, "state": PENDING, "done": 0, "total": 0,
                "detail": "", "reason": "", "t_ms": None, "weight": WEIGHTS[k]}
            for k, label in STAGES
        }
        self._t0: dict[str, float] = {}
        self.pages: dict[str, Any] = {"total": 0, "stage": None, "done": 0}
        self.notices: list[str] = []
        self._pct = 0.0
        self.error: Optional[str] = None

    # -- events --------------------------------------------------------
    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change(self)

    def start(self, key: str, total: int = 0, detail: str = "") -> None:
        s = self.stages[key]
        if s["state"] in (ACTIVE, DONE):  # a finished stage keeps its real time and counts
            return
        s.update(state=ACTIVE, done=0, total=total, detail=detail, reason="", t_ms=None)
        self._t0[key] = time.monotonic()
        self._changed()

    def tick(self, key: str, done: int, total: Optional[int] = None, detail: Optional[str] = None) -> None:
        s = self.stages[key]
        if s["state"] == DONE:
            return
        if s["state"] != ACTIVE:
            self.start(key)
        s["done"] = done
        if total is not None:
            s["total"] = total
        if detail is not None:
            s["detail"] = detail
        if key in ("ocr", "rebuild") and self.pages["total"]:
            self.pages.update(stage=key, done=done)
        self._changed()

    def finish(self, key: str, detail: Optional[str] = None) -> None:
        s = self.stages[key]
        if s["state"] == DONE:
            return
        t0 = self._t0.get(key)
        s["t_ms"] = int((time.monotonic() - t0) * 1000) if t0 is not None else s["t_ms"]
        s["state"] = DONE
        if s["total"]:
            s["done"] = s["total"]
        if detail is not None:
            s["detail"] = detail
        if key in ("ocr", "rebuild") and self.pages["total"]:
            self.pages.update(stage=key, done=self.pages["total"])
        self._changed()

    def skip(self, key: str, reason: str) -> None:
        s = self.stages[key]
        if s["state"] in (DONE, ACTIVE):
            return
        s.update(state=SKIPPED, reason=reason)
        self._changed()

    def set_pages(self, total: int) -> None:
        self.pages.update(total=total, stage=None, done=0)
        self._changed()

    def add_notice(self, text: str) -> None:
        if text and text not in self.notices:
            self.notices.append(text)
            self._changed()

    def mark_done(self, key: str, t_ms: int, detail: str = "") -> None:
        self.stages[key].update(state=DONE, t_ms=t_ms, detail=detail)

    def fail(self, message: str) -> None:
        """Mark the stage that was running (or the last one touched) as failed."""
        active = [k for k, _ in STAGES if self.stages[k]["state"] == ACTIVE]
        key = active[-1] if active else next(
            (k for k, _ in reversed(STAGES) if self.stages[k]["state"] != PENDING), "analyse"
        )
        t0 = self._t0.get(key)
        s = self.stages[key]
        s.update(state=FAILED, detail=message[:300], t_ms=int((time.monotonic() - t0) * 1000) if t0 else None)
        self.error = message
        self._changed()

    def complete(self) -> None:
        """Success: close anything still open, mark untouched stages as not needed."""
        for k, _ in STAGES:
            st = self.stages[k]["state"]
            if st == ACTIVE:
                self.finish(k)
            elif st == PENDING:
                self.stages[k].update(state=SKIPPED, reason="Not needed for this file")
        self._pct = 100.0
        self._changed()

    # -- derived -------------------------------------------------------
    def pct(self) -> float:
        applicable = [s for s in self.stages.values() if s["state"] != SKIPPED]
        total_w = sum(s["weight"] for s in applicable) or 1.0
        acc = 0.0
        for s in applicable:
            if s["state"] == DONE:
                acc += s["weight"]
            elif s["state"] == ACTIVE and s["total"]:
                acc += s["weight"] * max(0.0, min(1.0, s["done"] / s["total"]))
        value = min(99.0, 100.0 * acc / total_w) if self._pct < 100.0 else 100.0
        self._pct = max(self._pct, value)  # never moves backwards
        return round(self._pct, 1)

    def eta_s(self) -> Optional[int]:
        s = self.stages["translate"]
        t0 = self._t0.get("translate")
        if s["state"] != ACTIVE or not t0 or s["done"] < 1 or s["total"] <= s["done"]:
            return None
        elapsed = time.monotonic() - t0
        return int(elapsed * (s["total"] - s["done"]) / s["done"])

    def current_key(self) -> Optional[str]:
        for k, _ in STAGES:
            if self.stages[k]["state"] in (ACTIVE, FAILED):
                return k
        return None

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        out = []
        for k, _ in STAGES:
            s = dict(self.stages[k])
            if s["state"] == ACTIVE and k in self._t0:
                s["t_ms"] = int((now - self._t0[k]) * 1000)
            if k == "translate" and s["state"] == ACTIVE and k in self._t0 and s["done"]:
                s["rate"] = round(s["done"] / max(now - self._t0[k], 1e-3), 1)
            out.append(s)
        return {
            "stages": out,
            "pages": dict(self.pages),
            "notices": list(self.notices),
            "pct": self.pct(),
            "eta_s": self.eta_s(),
            "error": self.error,
        }


def default_snapshot(status: str, queue_position: Optional[int] = None) -> dict[str, Any]:
    """What to show before the worker has produced a real snapshot (queued jobs)."""
    t = Tracker()
    if status == "queued":
        t.start("queued", detail=(f"{queue_position - 1} ahead" if queue_position and queue_position > 1 else "waiting for the translator"))
    return t.snapshot()


_tracker: ContextVar[Optional[Tracker]] = ContextVar("bhashini_stage_tracker", default=None)


@contextmanager
def track(tracker: Tracker) -> Iterator[Tracker]:
    token = _tracker.set(tracker)
    try:
        yield tracker
    finally:
        _tracker.reset(token)


def _t() -> Optional[Tracker]:
    return _tracker.get()


def start(key: str, total: int = 0, detail: str = "") -> None:
    if (t := _t()) is not None:
        t.start(key, total, detail)


def tick(key: str, done: int, total: Optional[int] = None, detail: Optional[str] = None) -> None:
    if (t := _t()) is not None:
        t.tick(key, done, total, detail)


def finish(key: str, detail: Optional[str] = None) -> None:
    if (t := _t()) is not None:
        t.finish(key, detail)


def skip(key: str, reason: str) -> None:
    if (t := _t()) is not None:
        t.skip(key, reason)


def set_pages(total: int) -> None:
    if (t := _t()) is not None:
        t.set_pages(total)
