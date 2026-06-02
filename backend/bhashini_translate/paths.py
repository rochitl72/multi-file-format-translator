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

# IIITH onemtbig (CTranslate2 + SentencePiece), Triton version dir layout.
IIITH_ONEMTBIG_VERSION_DIR = (
    REPO_ROOT / "bhashini_iiith-2" / "onemtbig" / "models" / "model_onemtbig" / "1"
)
