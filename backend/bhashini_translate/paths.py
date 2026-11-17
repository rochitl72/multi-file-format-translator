"""Paths anchored at the repository root.

The ``bhashini_translate`` package lives under ``backend/``; model weights and
``var/`` stay at the repository root (sibling of ``backend/``).
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
BACKEND_ROOT = PACKAGE_DIR.parent
REPO_ROOT = BACKEND_ROOT.parent
TOOLS_JSX_EXTRACTOR = BACKEND_ROOT / "tools" / "extract_jsx.js"

# Vendored, repo-tracked assets (see scripts/vendor_assets.sh). Nothing under
# this package should fetch a font or OCR language pack over the network at
# run time — these two directories are the single source of truth.
ASSETS_DIR = PACKAGE_DIR / "assets"
VENDORED_FONTS_DIR = ASSETS_DIR / "fonts"
VENDORED_TESSDATA_DIR = ASSETS_DIR / "tessdata"

# IIITH onemtbig (CTranslate2 + SentencePiece), Triton version dir layout.
IIITH_ONEMTBIG_VERSION_DIR = (
    REPO_ROOT / "bhashini_iiith-2" / "onemtbig" / "models" / "model_onemtbig" / "1"
)
