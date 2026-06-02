"""File formats: **how each file type** is turned into strings and back.

All concrete drivers live in this same directory (``*.py`` next to this file),
not in a nested ``plugins/`` folder — one less level to navigate.

---------------------------------------------------------------------------
What the pipeline does with this package
---------------------------------------------------------------------------
1. **Pick a driver** — :func:`~bhashini_translate.format_registry.get_handler`
   looks at the file extension (``.pdf``, ``.csv``, …).
2. **extract** — That driver reads the file and returns ``(segments, context)``.
3. **translate** — :mod:`bhashini_translate.translator` (outside this package).
4. **rebuild** — The same driver merges translated strings using ``context``.

---------------------------------------------------------------------------
Where things live
---------------------------------------------------------------------------
* **Registry + abstract API** — ``bhashini_translate/format_registry.py`` (import
  this from backend code without loading all format modules).
* **Concrete formats** — this directory: ``csv.py``, ``html.py``, ``json_format.py``, …
  (each calls ``register(...)`` at import time).
* **PDF rendering (MuPDF)** — ``bhashini_translate/pdf/``; ``pdf.py`` here only registers
  :class:`bhashini_translate.pdf.PdfHandler`.

**Numbered translation flow (all repos):** see ``TRANSLATION_FLOW.md`` at the repository root.
"""

from __future__ import annotations

from bhashini_translate.format_registry import BaseHandler, get_handler

# Side-effect: load every format module so ``register()`` fills the registry.
from . import csv  # noqa: F401
from . import htm  # noqa: F401
from . import html  # noqa: F401
from . import javascript  # noqa: F401
from . import json_format  # noqa: F401
from . import jsx  # noqa: F401
from . import markdown  # noqa: F401
from . import pdf  # noqa: F401
from . import tex  # noqa: F401
from . import tsx  # noqa: F401
from . import tsv  # noqa: F401
from . import txt  # noqa: F401
from . import typescript  # noqa: F401
from . import xhtml  # noqa: F401

from .csv import CsvHandler
from .html_document import (
    HtmFileHandler,
    HtmlFileHandler,
    HtmlMarkupHandler,
    XhtmlFileHandler,
)
from .json_format import JsonHandler
from .jsx_common import (
    JavascriptWithJsxHandler,
    JsxFileHandler,
    JsxSourceHandler,
    TsxFileHandler,
    TypescriptWithJsxHandler,
)
from .markdown import MarkdownHandler
from .pdf import PdfHandler
from .tex import TexHandler
from .tsv import TsvHandler
from .txt import TxtHandler

HtmlHandler = HtmlFileHandler
JsxHandler = JsxFileHandler

__all__ = [
    "BaseHandler",
    "CsvHandler",
    "get_handler",
    "HtmFileHandler",
    "HtmlFileHandler",
    "HtmlHandler",
    "HtmlMarkupHandler",
    "JsonHandler",
    "JavascriptWithJsxHandler",
    "JsxFileHandler",
    "JsxHandler",
    "JsxSourceHandler",
    "MarkdownHandler",
    "PdfHandler",
    "TexHandler",
    "TsxFileHandler",
    "TsvHandler",
    "TxtHandler",
    "TypescriptWithJsxHandler",
    "XhtmlFileHandler",
]
