"""HTML documents (`.html`)."""

from __future__ import annotations

from .base import register
from .html_document import HtmlFileHandler

register(HtmlFileHandler())
