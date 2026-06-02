"""Infer PDF ``font_family`` / ``font_weight`` from embedded Latin font names + metrics.

PyMuPDF exposes each span's ``font`` string (e.g. ``NimbusRomNo9L-Regu``, ``Arial-BoldMT``).
We map those to ``serif`` | ``sans`` | ``mono`` and ``regular`` | ``semibold`` | ``bold`` so the
rebuild step can pick the closest Noto / Naskh face for the *target* script.
"""

from __future__ import annotations

import re
from typing import Iterable

# IEEE-style numbered section heading
_SECTION_HEADING_RE = re.compile(r"^[IVXLCM]{1,4}\.\s+\S", re.IGNORECASE)

_SERIF_SUBSTR = (
    "times",
    "timesnewroman",
    "nimbusrom",
    "nimbusromano",
    "minion",
    "charter",
    "palatino",
    "garamond",
    "century",
    "bookman",
    "georgia",
    "cambria",
    "constantia",
    "notoserif",
    "ptserif",
    "sourceserif",
    "libertine",
    "utopia",
    "schoolbook",
    "bodoni",
    "caslon",
    "footlight",
    "rockwell",
    "dejavuserif",
    "liberationserif",
    "ibmplexserif",
    "merriweather",
    "lora",
    "cmr",
    "cmbx",
    "cmsy",
    "cmti",
    "computerroman",
    "computermodern",
    "latinmodern",
    "lmroman",
    "stmary",
)

_SANS_SUBSTR = (
    "helvetica",
    "arial",
    "calibri",
    "univers",
    "franklin",
    "franklingothic",
    "segoe",
    "verdana",
    "trebuchet",
    "aptos",
    "corbel",
    "comicsans",
    "impact",
    "opensans",
    "roboto",
    "lato",
    "ubuntu",
    "oxygen",
    "notosans",
    "dejavusans",
    "liberationsans",
    "ibmplexsans",
    "myriad",
    "optimanova",
)

# Match sans after serif exclusion (``notoserif`` contains ``serif``)
_MONO_SUBSTR = (
    "courier",
    "monaco",
    "consolas",
    "menlo",
    "monospace",
    "typewriter",
    "nimbusmono",
    "lucidaconsole",
    "andalemono",
    "robotomono",
    "sourcecode",
    "notosansmono",
    "ibmplexmono",
    "fira code",
    "firacode",
    "inconsolata",
    "lucidatypewriter",
)

_BOLD_NAME = ("bold", "black", "heavy", "bd", "-b", "bld")
_SEMI_NAME = ("semibold", "demi", "demibold", "medium", "med", "md", "smbd", "db")
_ITALIC_NAME = ("italic", "oblique", "it", "ital", "slanted")


def _lower_fonts(fonts: Iterable[str]) -> list[str]:
    out: list[str] = []
    for f in fonts:
        s = (f or "").strip().lower().replace(" ", "")
        if s and s not in out:
            out.append(s)
    return out


def _any_sub(hay: str, subs: tuple[str, ...]) -> bool:
    return any(k in hay for k in subs)


def classify_source_fonts(
    font_names: list[str],
    flags_or: int,
    max_fontsize: float,
    text: str,
) -> tuple[str, str]:
    """Return ``(font_family, font_weight)``.

    ``font_family``: ``serif`` | ``sans`` | ``mono``
    ``font_weight``: ``regular`` | ``semibold`` | ``bold``
    """
    fonts = _lower_fonts(font_names)

    mono_score = sum(1 for f in fonts if _any_sub(f, _MONO_SUBSTR))
    serif_score = sum(1 for f in fonts if _any_sub(f, _SERIF_SUBSTR))
    sans_score = sum(1 for f in fonts if _any_sub(f, _SANS_SUBSTR) and "notoserif" not in f)

    if mono_score > 0 and mono_score >= serif_score and mono_score >= sans_score:
        family = "mono"
    elif serif_score > sans_score:
        family = "serif"
    elif sans_score > serif_score:
        family = "sans"
    elif serif_score > 0:
        family = "serif"
    else:
        family = "sans"

    joined = "|".join(fonts)

    bold_name = _any_sub(joined, _BOLD_NAME)
    semi_name = _any_sub(joined, _SEMI_NAME) and not bold_name

    italic_name = any(k in f for f in fonts for k in _ITALIC_NAME) or any(
        "ital" in f for f in fonts
    )

    if (flags_or & 16) != 0 or bold_name:
        weight = "bold"
    elif max_fontsize >= 18.5:
        # Title-sized lines (often Nimbus Rom Regular at ~24 pt).
        weight = "bold"
    elif semi_name:
        weight = "semibold"
    elif ((flags_or & 2) != 0 or italic_name) and not bold_name:
        # Italic / oblique body (e.g. ``ReguItal``): slightly heavier cut when available.
        weight = "semibold"
    elif max_fontsize >= 14.5:
        weight = "semibold"
    else:
        stripped = (text or "").strip()
        if _SECTION_HEADING_RE.match(stripped):
            weight = "semibold"
        else:
            weight = "regular"

    # Substantial headings that are still marked Regular in the PDF (common in IEEE).
    if weight == "regular" and max_fontsize >= 17.0:
        weight = "bold"

    return family, weight


def span_flags_or(spans: list[dict]) -> int:
    n = 0
    for s in spans:
        n |= int(s.get("flags") or 0)
    return n


def unique_span_fonts(spans: list[dict]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in spans:
        fn = (s.get("font") or "").strip()
        if fn and fn not in seen:
            seen.add(fn)
            out.append(fn)
    return out
