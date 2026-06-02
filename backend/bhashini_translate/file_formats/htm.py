"""HTML documents (`.htm`)."""

from __future__ import annotations

from .base import register
from .html_document import HtmFileHandler

register(HtmFileHandler())
