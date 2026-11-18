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

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator, Optional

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


def notice(text: str) -> None:
    """A short human-readable remark about this run (e.g. "source language corrected")."""
    cb = _notice_cb.get()
    if cb is not None:
        cb(text)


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
