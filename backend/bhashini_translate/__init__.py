"""Bhashini-powered file translator.

Public surface::

    from bhashini_translate import Translator, SCHEDULED_LANGUAGES
    from bhashini_translate.pipeline import translate_file

``translate_file`` is also available as ``bhashini_translate.translate_file`` via lazy
loading so ``import bhashini_translate`` stays light. The PDF backend imports
:class:`~bhashini_translate.format_registry.BaseHandler` from :mod:`bhashini_translate.format_registry`
so it never depends on loading every format plugin first.
"""
from __future__ import annotations

import os as _os

from .paths import VENDORED_TESSDATA_DIR
from .languages import SCHEDULED_LANGUAGES, FLORES_CODES, normalize_lang
from .translator import Translator

# Point Tesseract at the repo's own vendored language packs by default, so a
# deployment never has to export TESSDATA_PREFIX in a shell rc file (Phase 0:
# no part of this app should depend on run-time environment it didn't set
# itself). An operator can still override with a real TESSDATA_PREFIX.
_os.environ.setdefault("TESSDATA_PREFIX", str(VENDORED_TESSDATA_DIR))


def __getattr__(name: str):
    if name == "translate_file":
        from .pipeline import translate_file as tf

        return tf
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "SCHEDULED_LANGUAGES",
    "FLORES_CODES",
    "Translator",
    "normalize_lang",
    "translate_file",
]
