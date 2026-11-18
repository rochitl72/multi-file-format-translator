"""Catch a wrongly chosen *source* language before the model sees the text.

The model is told which language the text is in; if that is wrong (Tamil text
labelled English, say) it silently produces junk. Here the script of the
extracted text is compared with the script of the selected language:

* same script                          -> fine, nothing to do
* different script, one language uses it (Tamil, Telugu, ...) -> switch automatically
* different script, several languages use it (Devanagari, Arabic, ...)
                                       -> stop and ask the user to pick one

The check is deliberately conservative so that genuinely mixed documents are
left alone: it only acts when one *other* script clearly dominates (>= 80 % of
the letters) and the selected language's own script is nearly absent (<= 10 %).
"""
from __future__ import annotations

from dataclasses import dataclass

from .languages import (
    ENGLISH,
    SCHEDULED_LANGUAGES,
    iso_to_script,
    languages_for_script,
    normalize_lang,
    script_shares,
)

MIN_LETTERS = 40  # too little text to judge
DOMINANT = 0.80
SELECTED_MAX = 0.10
SAMPLE_CHARS = 30000

_SCRIPT_NAMES = {
    "Latn": "Latin", "Deva": "Devanagari", "Beng": "Bengali", "Guru": "Gurmukhi", "Gujr": "Gujarati",
    "Orya": "Odia", "Taml": "Tamil", "Telu": "Telugu", "Knda": "Kannada", "Mlym": "Malayalam",
    "Arab": "Arabic", "Mtei": "Meitei", "Olck": "Ol Chiki",
}
_NAMES = {iso: name for iso, name, _ in SCHEDULED_LANGUAGES}
_NAMES[ENGLISH[0]] = ENGLISH[1]


class SourceLanguageError(ValueError):
    """The text is clearly not in the selected language and we cannot tell which one it is."""


@dataclass
class Verdict:
    action: str  # "ok" | "switch"
    src: str
    notice: str | None = None


def check_source(segments: list[str], src: str) -> Verdict:
    src = normalize_lang(src)
    text = "\n".join(segments)[:SAMPLE_CHARS]
    shares = script_shares(text)
    letters = sum(1 for c in text if c.isalpha())
    if letters < MIN_LETTERS or not shares:
        return Verdict("ok", src)

    detected, share = max(shares.items(), key=lambda kv: kv[1])
    selected = "Latn" if src == "en" else iso_to_script(src)
    if not selected or detected == selected or share < DOMINANT or shares.get(selected, 0.0) > SELECTED_MAX:
        return Verdict("ok", src)

    candidates = languages_for_script(detected)
    sname = _NAMES.get(src, src)
    dname = _SCRIPT_NAMES.get(detected, detected)
    if len(candidates) == 1:
        iso, name = candidates[0]
        return Verdict(
            "switch",
            iso,
            f"The document is written in {dname} script, not {sname}. Translating from {name} instead.",
        )
    if not candidates:
        return Verdict("ok", src)
    names = ", ".join(n for _, n in candidates)
    raise SourceLanguageError(
        f"The document looks like {dname} script text, but the source language is set to {sname}. "
        f"Choose the correct source language ({names}) and try again."
    )
