"""PDF (``.pdf``) — registers :class:`~bhashini_translate.pdf.PdfHandler` (layout-preserving by default)."""

from __future__ import annotations

from .base import register
from ..pdf import PdfHandler

register(PdfHandler())

__all__ = ["PdfHandler"]
