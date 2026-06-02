"""Format registry: ``BaseHandler``, ``register``, ``get_handler``.

This module sits **at the package root** (not under ``file_formats/``) so the
PDF backend can do::

    from bhashini_translate.format_registry import BaseHandler

without importing every format plugin first (avoids circular imports with
``bhashini_translate.pdf``).

**Mental model (3 steps)** — every file type implements the same contract:

1. **extract(path)** → ``(list[str], context)`` — pull human text into a flat list.
2. **translate** — the NMT model replaces each string (pipeline; not in this file).
3. **rebuild(translated, context)** — write those strings back into a file body.

Concrete classes live in :mod:`bhashini_translate.file_formats` (one ``*.py`` driver per extension family).

**Per-extension behaviour:** see module docstrings under :mod:`bhashini_translate.file_formats`.
"""

from __future__ import annotations

import os
from typing import Any, Tuple


class BaseHandler:
    extensions: tuple[str, ...] = ()
    name: str = "base"
    binary: bool = False
    needs_target_lang: bool = False

    def extract(self, path: str, **opts) -> Tuple[list[str], Any]:
        """Return (segments_to_translate, opaque_context_for_rebuild)."""
        raise NotImplementedError

    def rebuild(self, translated: list[str], context: Any):
        """Return either str (text formats) or bytes (binary formats like PDF)."""
        raise NotImplementedError


_REGISTRY: dict[str, BaseHandler] = {}


def register(handler: BaseHandler) -> None:
    for ext in handler.extensions:
        _REGISTRY[ext.lower()] = handler


def get_handler(path: str) -> BaseHandler:
    ext = os.path.splitext(path)[1].lower()
    if ext not in _REGISTRY:
        raise ValueError(
            f"Unsupported file extension: {ext!r}. "
            f"Supported: {sorted(_REGISTRY)}"
        )
    return _REGISTRY[ext]
