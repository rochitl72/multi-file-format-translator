"""Evaluation scope for IIITH onemtbig v1.0 (22 scheduled Indic languages + English).

Used by ``scripts/eval_onemtbig.py``. Directions:
  - English ↔ each of the 22 Indic languages (44 pairs)
  - Indic ↔ Indic among a 10-language representative subset (90 pairs)
"""

from __future__ import annotations

# 22 scheduled Indian languages (ISO), same order as backend/bhashini_translate/languages.py
INDIC_22: tuple[str, ...] = (
    "as",
    "bn",
    "brx",
    "doi",
    "gu",
    "hi",
    "kn",
    "ks",
    "gom",
    "mai",
    "ml",
    "mni",
    "mr",
    "ne",
    "or",
    "pa",
    "sa",
    "sat",
    "sd",
    "ta",
    "te",
    "ur",
)

# Representative subset for Indic↔Indic (scripts + families)
INDIC_SUBSET_10: tuple[str, ...] = (
    "hi",
    "bn",
    "gu",
    "mr",
    "ta",
    "te",
    "ml",
    "kn",
    "ur",
    "pa",
)

ENGLISH = "en"

# Project ISO → onemtbig short keys (see iiith_onemtbig._CANONICAL_TO_ONEMT_KEY + mn for Manipuri)
ISO_TO_MODEL_KEY: dict[str, str] = {
    "ne": "np",
    "sd": "sn",
    "mni": "mn",
}


def en_indic_directions() -> list[tuple[str, str]]:
    """en→Indic and Indic→en for all 22 languages."""
    out: list[tuple[str, str]] = []
    for lang in INDIC_22:
        out.append((ENGLISH, lang))
        out.append((lang, ENGLISH))
    return out


def indic_subset_directions() -> list[tuple[str, str]]:
    """All ordered Indic→Indic pairs within INDIC_SUBSET_10 (90 directions)."""
    out: list[tuple[str, str]] = []
    for src in INDIC_SUBSET_10:
        for tgt in INDIC_SUBSET_10:
            if src != tgt:
                out.append((src, tgt))
    return out


def all_evaluation_directions() -> list[tuple[str, str]]:
    """134 directions: 44 En↔Indic + 90 Indic subset."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for pair in en_indic_directions() + indic_subset_directions():
        if pair not in seen:
            seen.add(pair)
            out.append(pair)
    return out


def direction_label(src: str, tgt: str) -> str:
    return f"{src}-{tgt}"
