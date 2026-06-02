"""Re-export :mod:`bhashini_translate.format_registry` for format modules in this package.

Each format module uses ``from .base import register`` so it does not need to know
the registry file name.
"""

from __future__ import annotations

from bhashini_translate.format_registry import (  # noqa: F401
    BaseHandler,
    _REGISTRY,
    get_handler,
    register,
)

__all__ = ["BaseHandler", "get_handler", "register", "_REGISTRY"]
