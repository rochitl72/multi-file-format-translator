"""Language code registry for the 22 scheduled Indian languages.

Translation uses the IIITH **onemtbig** multilingual model; FLORES-style codes
(e.g. `hin_Deva`) are still used for PDF font / script resolution.
"""
from __future__ import annotations

# (iso, friendly_name, flores_code)
# FLORES codes are used for PDF font / script resolution. The MT model is
# IIITH onemtbig (see `iiith_onemtbig.py`).
SCHEDULED_LANGUAGES = [
    ("as", "Assamese",  "asm_Beng"),
    ("bn", "Bengali",   "ben_Beng"),
    ("brx", "Bodo",     "brx_Deva"),
    ("doi", "Dogri",    "doi_Deva"),
    ("gu", "Gujarati",  "guj_Gujr"),
    ("hi", "Hindi",     "hin_Deva"),
    ("kn", "Kannada",   "kan_Knda"),
    ("ks", "Kashmiri",  "kas_Arab"),  # Perso-Arabic; kas_Deva also exists
    ("gom", "Konkani",  "gom_Deva"),
    ("mai", "Maithili", "mai_Deva"),
    ("ml", "Malayalam", "mal_Mlym"),
    ("mni", "Manipuri", "mni_Mtei"),  # Meitei script
    ("mr", "Marathi",   "mar_Deva"),
    ("ne", "Nepali",    "npi_Deva"),
    ("or", "Odia",      "ory_Orya"),
    ("pa", "Punjabi",   "pan_Guru"),
    ("sa", "Sanskrit",  "san_Deva"),
    ("sat", "Santali",  "sat_Olck"),
    ("sd", "Sindhi",    "snd_Arab"),
    ("ta", "Tamil",     "tam_Taml"),
    ("te", "Telugu",    "tel_Telu"),
    ("ur", "Urdu",      "urd_Arab"),
]

ENGLISH = ("en", "English", "eng_Latn")

# Lookup tables -------------------------------------------------------------
FLORES_CODES = {iso: flores for iso, _, flores in SCHEDULED_LANGUAGES}
FLORES_CODES["en"] = ENGLISH[2]

_NAME_TO_ISO = {name.lower(): iso for iso, name, _ in SCHEDULED_LANGUAGES}
_NAME_TO_ISO["english"] = "en"
_FLORES_TO_ISO = {flores: iso for iso, _, flores in SCHEDULED_LANGUAGES}
_FLORES_TO_ISO[ENGLISH[2]] = "en"


def normalize_lang(code: str) -> str:
    """Accept 'hi', 'Hindi', 'hin_Deva' and return canonical ISO ('hi')."""
    if not code:
        raise ValueError("Empty language code")
    c = code.strip()
    if c in FLORES_CODES:        # already ISO
        return c
    if c in _FLORES_TO_ISO:      # FLORES form
        return _FLORES_TO_ISO[c]
    if c.lower() in _NAME_TO_ISO:
        return _NAME_TO_ISO[c.lower()]
    raise ValueError(
        f"Unknown language: {code!r}. "
        f"Supported ISO codes: en, {', '.join(iso for iso, _, _ in SCHEDULED_LANGUAGES)}"
    )


def to_flores(code: str) -> str:
    return FLORES_CODES[normalize_lang(code)]


def all_indic_isos() -> list[str]:
    return [iso for iso, _, _ in SCHEDULED_LANGUAGES]


# OCR (Tesseract) uses 3-letter traineddata language codes (e.g. "hin", "tam").
# We map our ISO codes to those Tesseract codes so "OCR all 22 languages" can
# be done with a single Tesseract invocation.
_TESSERACT_ISO_TO_LANG: dict[str, str] = {
    "as": "asm",   # Assamese
    "bn": "ben",   # Bengali
    "brx": "brx",  # Bodo
    "doi": "doi",  # Dogri
    "gu": "guj",   # Gujarati
    "hi": "hin",   # Hindi
    "kn": "kan",   # Kannada
    "ks": "kas",   # Kashmiri
    "gom": "gom",  # Konkani
    "mai": "mai",  # Maithili
    "ml": "mal",   # Malayalam
    "mni": "mni",  # Manipuri (Meitei Mayek)
    "mr": "mar",   # Marathi
    "ne": "nep",   # Nepali
    "or": "ori",   # Odia (Oriya)
    "pa": "pan",   # Punjabi
    "sa": "san",   # Sanskrit
    "sat": "sat",  # Santali
    "sd": "snd",   # Sindhi
    "ta": "tam",   # Tamil
    "te": "tel",   # Telugu
    "ur": "urd",   # Urdu
}


def _tesseract_installed_langs() -> set[str]:
    """Best-effort detection of installed Tesseract traineddata languages.

    Uses `tesseract --list-langs` output when available; otherwise returns an
    empty set (caller should fall back to English-only).
    """
    import subprocess
    import re

    try:
        out = subprocess.check_output(
            ["tesseract", "--list-langs"],
            stderr=subprocess.STDOUT,
            text=True,
        )
    except Exception:
        return set()

    # Typical output:
    # List of available languages in "/.../tessdata/":
    #   eng
    #   osd
    #   snum
    codes: set[str] = set()
    for line in out.splitlines():
        m = re.match(r"^\s*([a-zA-Z0-9_]+)\s*$", line)
        if m:
            codes.add(m.group(1))

    # Remove common header tokens accidentally captured.
    codes.discard("List")
    codes.discard("available")
    codes.discard("languages")
    return codes


def tesseract_langs_all() -> str:
    """Return a single Tesseract `-l` value covering all 22 scheduled languages.

    Output is suitable for `pytesseract(..., lang=<returned_string>)`, using
    plus-separated language codes, e.g. `eng+hin+tam+...`.
    """
    wanted = ["eng"]
    for iso in all_indic_isos():
        wanted.append(_TESSERACT_ISO_TO_LANG[iso])

    installed = _tesseract_installed_langs()
    if not installed:
        # If we cannot detect installed packs, still return full list; OCR may
        # fail for missing languages (but this keeps CLI behavior usable).
        return "+".join(wanted)

    # Filter to what is installed so OCR doesn't error on unknown lang codes.
    filtered = [code for code in wanted if code in installed]
    return "+".join(filtered) if filtered else "eng"


def tesseract_lang_from_iso(iso: str) -> str:
    """Map ISO language code (e.g. 'hi') to Tesseract traineddata code (e.g. 'hin')."""
    c = normalize_lang(iso)
    if c == "en":
        return "eng"
    return _TESSERACT_ISO_TO_LANG[c]


# Unicode block ranges per FLORES script suffix. Used to detect when a PDF's
# "digital" text is actually a legacy non-Unicode Indic font (visible glyphs
# look like Devanagari/Odia/etc but the bytes are Latin / WinAnsiEncoding).
SCRIPT_UNICODE_RANGES: dict[str, list[tuple[int, int]]] = {
    "Latn": [(0x0041, 0x007A), (0x00C0, 0x024F)],
    "Deva": [(0x0900, 0x097F), (0xA8E0, 0xA8FF)],
    "Beng": [(0x0980, 0x09FF)],
    "Guru": [(0x0A00, 0x0A7F)],
    "Gujr": [(0x0A80, 0x0AFF)],
    "Orya": [(0x0B00, 0x0B7F)],
    "Taml": [(0x0B80, 0x0BFF)],
    "Telu": [(0x0C00, 0x0C7F)],
    "Knda": [(0x0C80, 0x0CFF)],
    "Mlym": [(0x0D00, 0x0D7F)],
    "Arab": [(0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)],
    "Mtei": [(0xABC0, 0xABFF)],
    "Olck": [(0x1C50, 0x1C7F)],
}


def iso_to_script(iso: str) -> str:
    """Return the FLORES script suffix for a language ISO (e.g. 'or' -> 'Orya').

    Returns an empty string if the language is unknown.
    """
    try:
        flores = to_flores(iso)
    except Exception:
        return ""
    return flores.split("_", 1)[1] if "_" in flores else ""


def has_script_chars(text: str, script: str, min_count: int = 1) -> bool:
    """Return True if `text` contains at least `min_count` chars in `script`.

    For unknown / unmapped scripts returns True so the caller does not gate on
    a script we cannot detect.
    """
    ranges = SCRIPT_UNICODE_RANGES.get(script)
    if not ranges:
        return True
    cnt = 0
    for ch in text:
        code = ord(ch)
        for lo, hi in ranges:
            if lo <= code <= hi:
                cnt += 1
                if cnt >= min_count:
                    return True
                break
    return False


def languages_for_script(script: str) -> list[tuple[str, str]]:
    """All scheduled languages (iso, name) written in ``script`` (FLORES suffix)."""
    if script == "Latn":
        return [(ENGLISH[0], ENGLISH[1])]
    return [(iso, name) for iso, name, flores in SCHEDULED_LANGUAGES if flores.endswith("_" + script)]


def script_shares(text: str) -> dict[str, float]:
    """Share of the letters in ``text`` that belong to each known script (0..1)."""
    counts: dict[str, int] = {}
    total = 0
    for ch in text:
        if not ch.isalpha():
            continue
        total += 1
        code = ord(ch)
        for script, ranges in SCRIPT_UNICODE_RANGES.items():
            if any(lo <= code <= hi for lo, hi in ranges):
                counts[script] = counts.get(script, 0) + 1
                break
    return {k: v / total for k, v in counts.items()} if total else {}
