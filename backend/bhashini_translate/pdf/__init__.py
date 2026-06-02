"""PDF translation backend (MuPDF / PyMuPDF).

Layout-preserving and OCR reflow paths live in this subpackage. Other file
extensions use lighter drivers under :mod:`bhashini_translate.file_formats`.
"""

from .handler import PdfHandler

__all__ = ["PdfHandler"]
