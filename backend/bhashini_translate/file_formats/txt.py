"""Plain text (`.txt`) — line-based translation."""

from __future__ import annotations

from .base import register
from .line_text_common import LineBasedTextHandler


class TxtHandler(LineBasedTextHandler):
    extensions = (".txt",)
    name = "txt"


register(TxtHandler())
