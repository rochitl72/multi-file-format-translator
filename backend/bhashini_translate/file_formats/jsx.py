"""React JSX (`.jsx`)."""

from __future__ import annotations

from .base import register
from .jsx_common import JsxFileHandler

register(JsxFileHandler())
