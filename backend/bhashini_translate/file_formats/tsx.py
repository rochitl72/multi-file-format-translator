"""React TSX (`.tsx`)."""

from __future__ import annotations

from .base import register
from .jsx_common import TsxFileHandler

register(TsxFileHandler())
