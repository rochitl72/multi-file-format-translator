"""JavaScript (`.js`) — translatable segments only where JSX/Babel finds them."""

from __future__ import annotations

from .base import register
from .jsx_common import JavascriptWithJsxHandler

register(JavascriptWithJsxHandler())
