"""XHTML documents (`.xhtml`)."""

from __future__ import annotations

from .base import register
from .html_document import XhtmlFileHandler

register(XhtmlFileHandler())
