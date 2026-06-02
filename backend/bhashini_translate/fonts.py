"""Font manager for the 22 scheduled Indian scripts.

PDF rendering needs a font that contains glyphs for the target script *and*
performs proper shaping for complex scripts (Devanagari conjuncts, Tamil
ligatures, Bengali jukta-akshars, etc.). We use Google's Noto family
(Sans / Serif) from the ``googlefonts/noto-fonts`` tree, licensed under SIL OFL.

Tamil (``ta`` / script ``Taml``): default is **Mukta Malar** — one hinted TTF with
**Latin + Tamil** in the same design, so mixed technical PDFs avoid the “Latin
from a different fallback face” look you get with Tamil-only Noto + MuPDF
fallback.

**Layout-preserving PDF output** analyses **embedded source fonts** (PyMuPDF span
``font`` names + sizes + flags) and maps each line to the closest **Noto** face
for non-Tamil Indic scripts. **Tamil PDF** text always uses :func:`tamil_readable_system_font`
(Latha / Tamil Sangam MN / …); see ``pdf_font_for_style``.

For non-PDF format drivers, override Tamil with **`BHASHINI_TAMIL_FONT`**:

- ``latha`` — use **Latha** / **Vijaya** / **Nirmala** / **Tamil Sangam** when installed
  (see :func:`tamil_readable_system_font`); falls back to Noto if none found.
- ``mukta`` (default) — ``MuktaMalar-Regular`` (Google Fonts OFL)
- ``serif`` — ``NotoSerifTamil-Regular``
- ``serif-medium`` / ``serif-semibold`` — Medium / SemiBold Noto Serif Tamil
- ``sans`` / ``sans-medium`` — Noto Sans Tamil Regular / Medium

Aliases: ``sans-serif`` / ``ui`` → Sans Regular.

Strategy:
  1. On first use for a script, download the Noto TTF from the
     ``googlefonts/noto-fonts`` raw tree into ~/.cache/bhashini-translate/fonts/.
  2. Cache the path; subsequent calls are free.
  3. If the network is unavailable, fall back to a system font search
     (/System/Library/Fonts on macOS, /usr/share/fonts on Linux). If
     nothing is found, raise a clear error telling the user how to fix it.
"""
from __future__ import annotations

import logging
import os
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

# Stable raw URLs: googlefonts/noto-fonts (per-script notofonts/* repos moved paths; many 404 now).
_NOTO_FONTS_BASE = (
    "https://raw.githubusercontent.com/googlefonts/noto-fonts/main/hinted/ttf"
)

# Mukta Malar (google/fonts OFL): single file with Latin + Tamil — default for
# mixed PDFs so Latin and Tamil share one design. Noto options match formal
# Noto Serif Tamil + Noto Serif PDFs.
_MUKTA_MALAR = (
    "MuktaMalar-Regular.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/muktamalar/MuktaMalar-Regular.ttf",
)
_MUKTA_MALAR_SEMIBOLD = (
    "MuktaMalar-SemiBold.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/muktamalar/MuktaMalar-SemiBold.ttf",
)
_MUKTA_MALAR_BOLD = (
    "MuktaMalar-Bold.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/muktamalar/MuktaMalar-Bold.ttf",
)

# Map FLORES script suffix -> (cache filename, raw URL). Tamil (Taml) is resolved
# via `_tamil_noto_font()` so ``BHASHINI_TAMIL_FONT`` can choose Serif vs Sans.
_NOTO: dict[str, tuple[str, str]] = {
    "Latn": (
        "NotoSans-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSans/NotoSans-Regular.ttf",
    ),
    "Deva": (
        "NotoSansDevanagari-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansDevanagari/NotoSansDevanagari-Regular.ttf",
    ),
    "Beng": (
        "NotoSansBengali-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansBengali/NotoSansBengali-Regular.ttf",
    ),
    "Gujr": (
        "NotoSansGujarati-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansGujarati/NotoSansGujarati-Regular.ttf",
    ),
    "Guru": (
        "NotoSansGurmukhi-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansGurmukhi/NotoSansGurmukhi-Regular.ttf",
    ),
    "Knda": (
        "NotoSansKannada-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansKannada/NotoSansKannada-Regular.ttf",
    ),
    "Mlym": (
        "NotoSansMalayalam-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansMalayalam/NotoSansMalayalam-Regular.ttf",
    ),
    "Orya": (
        "NotoSansOriya-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansOriya/NotoSansOriya-Regular.ttf",
    ),
    "Telu": (
        "NotoSansTelugu-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansTelugu/NotoSansTelugu-Regular.ttf",
    ),
    "Arab": (
        "NotoSansArabic-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansArabic/NotoSansArabic-Regular.ttf",
    ),
    "Mtei": (
        "NotoSansMeeteiMayek-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansMeeteiMayek/NotoSansMeeteiMayek-Regular.ttf",
    ),
    "Olck": (
        "NotoSansOlChiki-Regular.ttf",
        f"{_NOTO_FONTS_BASE}/NotoSansOlChiki/NotoSansOlChiki-Regular.ttf",
    ),
}


def _tamil_noto_font() -> tuple[str, str]:
    """Return (cache_filename, url) for Tamil. Honors ``BHASHINI_TAMIL_FONT``."""
    b = _NOTO_FONTS_BASE
    raw = (os.environ.get("BHASHINI_TAMIL_FONT") or "mukta").strip().lower()
    if raw in ("sans-serif", "ui"):
        raw = "sans"
    choices: dict[str, tuple[str, str]] = {
        "mukta": _MUKTA_MALAR,
        "serif": (
            "NotoSerifTamil-Regular.ttf",
            f"{b}/NotoSerifTamil/NotoSerifTamil-Regular.ttf",
        ),
        "serif-medium": (
            "NotoSerifTamil-Medium.ttf",
            f"{b}/NotoSerifTamil/NotoSerifTamil-Medium.ttf",
        ),
        "serif-semibold": (
            "NotoSerifTamil-SemiBold.ttf",
            f"{b}/NotoSerifTamil/NotoSerifTamil-SemiBold.ttf",
        ),
        "sans": (
            "NotoSansTamil-Regular.ttf",
            f"{b}/NotoSansTamil/NotoSansTamil-Regular.ttf",
        ),
        "sans-medium": (
            "NotoSansTamil-Medium.ttf",
            f"{b}/NotoSansTamil/NotoSansTamil-Medium.ttf",
        ),
    }
    if raw not in choices:
        log.warning("Unknown BHASHINI_TAMIL_FONT=%r; using mukta.", raw)
        raw = "mukta"
    return choices[raw]


def script_for_iso(iso: str) -> str:
    """Return the FLORES script suffix for a language ISO code."""
    from .languages import to_flores
    flores = to_flores(iso)
    # flores codes look like 'hin_Deva', 'tam_Taml' etc.
    return flores.split("_", 1)[1]


def cache_dir() -> Path:
    base = Path(os.environ.get("BHASHINI_CACHE", Path.home() / ".cache" / "bhashini-translate"))
    p = base / "fonts"
    p.mkdir(parents=True, exist_ok=True)
    return p


def tamil_readable_system_font() -> Path | None:
    """Resolve a **Unicode Tamil UI** font (Latha-style) from the local machine.

    Priority: explicit ``BHASHINI_TAMIL_FONT_FILE`` → well-known filenames
    (``Latha.ttf`` on Windows, ``Vijaya`` / ``Tamil Sangam`` on macOS) →
    substring match on ``latha``, ``vijaya``, ``tamilsangam``, ``inaimathi``,
    ``nirmala``, ``kartika``, ``lohit`` + ``tamil`` in font dir trees.

    Output is UTF-8 Tamil from the model; the font must support Unicode Tamil
    (OpenType/GSUB). Latha is common on Windows; macOS often ships **Vijaya**
    or **Tamil Sangam MN** instead—those are returned when Latha is absent.
    """
    raw = (os.environ.get("BHASHINI_TAMIL_FONT_FILE") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_file():
            return p.resolve()

    windir = os.environ.get("WINDIR", "")
    flat_roots: list[Path] = []
    if windir:
        flat_roots.append(Path(windir) / "Fonts")
    flat_roots.extend(
        [
            Path("/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path.home() / "Library/Fonts",
        ]
    )
    lohit_roots = [
        Path("/usr/share/fonts/truetype/lohit-tamil"),
        Path("/usr/share/fonts/truetype/lohit-tamil-classical"),
    ]

    exact_names = (
        "Latha.ttf",
        "latha.ttf",
        "LathaB.ttf",
        "lathab.ttf",
        "Vijaya.ttf",
        "Vijaya.ttc",
        "Tamil Sangam MN.ttc",
        "Tamil MN.ttc",
        "Nirmala.ttf",
        "NirmalaUI.ttf",
        "NirmalaUI-Bold.ttf",
        "Samyak-Tamil.ttf",
    )
    for root in flat_roots + lohit_roots:
        if not root.is_dir():
            continue
        for fn in exact_names:
            cand = root / fn
            if cand.is_file():
                return cand.resolve()
        try:
            for cand in root.iterdir():
                if not cand.is_file():
                    continue
                low = cand.name.lower()
                if not low.endswith((".ttf", ".ttc", ".otf")):
                    continue
                if low.startswith("latha") or "latha" in low:
                    return cand.resolve()
        except OSError:
            continue

    substr_rank = (
        "latha",
        "vijaya",
        "tamilsangam",
        "inaimathi",
        "nirmala",
        "kartika",
    )

    def score_name(name: str) -> int | None:
        n = name.lower()
        if not n.endswith((".ttf", ".ttc", ".otf")):
            return None
        if "lohit" in n and "tamil" in n:
            return 50
        for i, sub in enumerate(substr_rank):
            if sub in n:
                return i
        return None

    best: tuple[int, Path] | None = None
    scan_roots = [r for r in flat_roots if r.is_dir()]
    ufonts = Path.home() / ".fonts"
    if ufonts.is_dir():
        scan_roots.append(ufonts)
    _max_scan = 5000
    _seen = 0
    for root in scan_roots:
        if not root.is_dir():
            continue
        try:
            for cand in root.rglob("*.ttf"):
                _seen += 1
                if _seen > _max_scan:
                    break
                if not cand.is_file():
                    continue
                sc = score_name(cand.name)
                if sc is None:
                    continue
                if best is None or sc < best[0] or (sc == best[0] and len(cand.name) < len(best[1].name)):
                    best = (sc, cand.resolve())
            if _seen <= _max_scan:
                for cand in root.rglob("*.ttc"):
                    _seen += 1
                    if _seen > _max_scan:
                        break
                    if not cand.is_file():
                        continue
                    sc = score_name(cand.name)
                    if sc is None:
                        continue
                    if best is None or sc < best[0] or (sc == best[0] and len(cand.name) < len(best[1].name)):
                        best = (sc, cand.resolve())
        except OSError:
            continue
        if _seen > _max_scan:
            break
    for root in lohit_roots:
        if not root.is_dir():
            continue
        try:
            for cand in root.glob("*.ttf"):
                if not cand.is_file():
                    continue
                sc = score_name(cand.name)
                if sc is None:
                    continue
                if best is None or sc < best[0]:
                    best = (sc, cand.resolve())
        except OSError:
            continue
    return best[1] if best else None


# ISO 15924 four-letter codes do not always appear in font filenames (e.g. Tamil
# is "Taml" but files use "Tamil"). Map script -> substrings to match .ttf names.
_SCRIPT_FONT_NAME_HINTS: dict[str, tuple[str, ...]] = {
    "Latn": ("notosans", "arial", "helvetica"),
    "Deva": ("devanagari", "deva", "notosansdeva"),
    "Beng": ("bengali", "beng", "notosansbeng"),
    "Gujr": ("gujarati", "gujr", "notosansguj"),
    "Guru": ("gurmukhi", "guru", "notosansguru"),
    "Knda": ("kannada", "knda", "notosanskann"),
    "Mlym": ("malayalam", "mlym", "notosansmala"),
    "Orya": ("oriya", "odia", "orya", "notosansory"),
    "Taml": (
        "tamil",
        "taml",
        "latha",
        "notosanstamil",
        "notoseriftamil",
        "seriftamil",
        "tamilsangam",
        "mukta",
        "malar",
    ),
    "Telu": ("telugu", "telu", "notosanstelu"),
    "Arab": ("arabic", "arab", "notosansarab"),
    "Mtei": ("meetei", "mtei", "notosansmeetei"),
    "Olck": ("olchiki", "olck", "notosansolchiki"),
}


def _system_fallback(script: str) -> Path | None:
    """Best-effort search for an installed font that covers the script."""
    hints = (script.lower(),) + _SCRIPT_FONT_NAME_HINTS.get(script, ())
    candidates: list[Path] = []
    for root in (
        Path("/System/Library/Fonts"),
        Path("/Library/Fonts"),
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".fonts",
    ):
        if not root.exists():
            continue
        for p in root.rglob("*.ttf"):
            name = p.name.lower()
            if any(h in name for h in hints if h):
                candidates.append(p)
    if not candidates:
        return None
    # Prefer Google Noto when multiple TTFs match (common on macOS).
    candidates.sort(key=lambda p: (0 if "noto" in p.name.lower() else 1, len(p.name)))
    return candidates[0]


def font_for_script(script: str) -> Path:
    """Return a local TTF path containing glyphs for the given script."""
    if script == "Taml":
        pref = (os.environ.get("BHASHINI_TAMIL_FONT") or "mukta").strip().lower()
        if pref in ("latha", "system"):
            ui = tamil_readable_system_font()
            if ui is not None:
                return ui
            if pref == "latha":
                log.warning(
                    "BHASHINI_TAMIL_FONT=latha but no Latha/Vijaya/Nirmala-like font found; "
                    "using bundled Tamil default.",
                )
        name, url = _tamil_noto_font()
    elif script in _NOTO:
        name, url = _NOTO[script]
    else:
        # Best-effort: assume Devanagari covers most missing cases (Sanskrit, Hindi, Marathi,
        # Konkani, Maithili, Nepali, Bodo, Dogri).
        log.warning("No explicit Noto entry for script %r; falling back to Devanagari.", script)
        name, url = _NOTO["Deva"]
    target = cache_dir() / name
    if target.exists() and target.stat().st_size > 0:
        return target
    log.info("Downloading %s -> %s", url, target)
    try:
        urllib.request.urlretrieve(url, target)
        return target
    except Exception as e:
        log.warning("Font download failed (%s); trying system fallback.", e)
        sysf = _system_fallback(script)
        if sysf:
            return sysf
        raise RuntimeError(
            f"Could not obtain a font for script {script!r}. "
            f"Either provide internet access on first run, or place a TTF "
            f"covering this script at {target}"
        ) from e


def font_for_iso(iso: str) -> Path:
    return font_for_script(script_for_iso(iso))


def _ensure_font_file(name: str, url: str) -> Path:
    target = cache_dir() / name
    if target.exists() and target.stat().st_size > 0:
        return target
    log.info("Downloading %s -> %s", url, target)
    try:
        urllib.request.urlretrieve(url, target)
        return target
    except Exception as e:
        log.warning("Font download failed (%s); trying system fallback.", e)
        script = "Taml"
        sysf = _system_fallback(script)
        if sysf:
            return sysf
        raise RuntimeError(
            f"Could not obtain font {name!r}. Place a TTF at {target} or fix network access."
        ) from e


# (sans_folder, serif_folder or None if no separate serif — use sans)
_NOTO_FOLDER_PAIR: dict[str, tuple[str, str | None]] = {
    "Latn": ("NotoSans", "NotoSerif"),
    "Deva": ("NotoSansDevanagari", "NotoSerifDevanagari"),
    "Beng": ("NotoSansBengali", "NotoSerifBengali"),
    "Gujr": ("NotoSansGujarati", "NotoSerifGujarati"),
    "Guru": ("NotoSansGurmukhi", "NotoSerifGurmukhi"),
    "Knda": ("NotoSansKannada", "NotoSerifKannada"),
    "Mlym": ("NotoSansMalayalam", "NotoSerifMalayalam"),
    "Orya": ("NotoSansOriya", "NotoSerifOriya"),
    "Telu": ("NotoSansTelugu", "NotoSerifTelugu"),
    "Taml": ("NotoSansTamil", "NotoSerifTamil"),
    # Arabic / Naskh: ``serif`` uses Naskh (traditional book hand); ``sans`` uses Sans Arabic.
    "Arab": ("NotoSansArabic", "NotoNaskhArabic"),
    "Mtei": ("NotoSansMeeteiMayek", None),
    "Olck": ("NotoSansOlChiki", None),
}


def _noto_weight_suffix_order(requested: str) -> list[str]:
    w = (requested or "regular").lower()
    if w == "bold":
        return ["Bold", "SemiBold", "Medium", "Regular"]
    if w == "semibold":
        return ["SemiBold", "Medium", "Bold", "Regular"]
    return ["Regular", "Medium", "SemiBold"]


def _download_first_available(candidates: list[tuple[str, str]]) -> Path:
    last: Exception | None = None
    for name, url in candidates:
        target = cache_dir() / name
        if target.exists() and target.stat().st_size > 0:
            return target
        try:
            urllib.request.urlretrieve(url, target)
            return target
        except Exception as e:
            last = e
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
    raise RuntimeError(
        f"Could not download any candidate font (last error: {last!r}). "
        f"Tried {len(candidates)} URLs."
    )


def _pdf_font_noto_folder(script: str, family_class: str) -> str:
    fc = (family_class or "sans").lower()
    pair = _NOTO_FOLDER_PAIR.get(script)
    if not pair:
        log.warning("Unknown script %r for PDF font; using Devanagari Sans.", script)
        pair = _NOTO_FOLDER_PAIR["Deva"]
    sans_f, serif_f = pair
    if fc == "mono":
        return "NotoSansMono" if script == "Latn" else (serif_f or sans_f)
    if fc == "serif":
        return serif_f or sans_f
    return sans_f


def pdf_font_for_style(
    iso: str,
    font_family: str,
    weight: str,
    *,
    tamil_pdf_font: str | None = None,
) -> Path:
    """Resolve a cached TTF path from **source PDF style** + target language.

    ``font_family`` is ``serif``, ``sans``, or ``mono``.
    ``weight`` is ``regular``, ``semibold``, or ``bold``.

    Inspects embedded Latin font names (via :mod:`bhashini_translate.pdf.font_mapping`) on
    each line, then picks the closest Noto face for the script implied by ``iso``.

    **Tamil (``tam_Taml``) PDF output** always uses :func:`tamil_readable_system_font`
    (**Latha** on Windows when installed, **Tamil Sangam MN** / **Vijaya** on macOS,
    **Lohit Tamil** on many Linux distros, or ``BHASHINI_TAMIL_FONT_FILE``). If none
    are found, falls back to **Noto Serif Tamil**. The ``tamil_pdf_font`` argument is
    kept for API compatibility and is **ignored** (single readable stack for all PDFs).
    """
    _ = tamil_pdf_font  # PDF Tamil face is fixed to Latha / system UI + Noto fallback.
    script = script_for_iso(iso)
    w = (weight or "regular").lower()
    if w not in ("regular", "semibold", "bold"):
        w = "regular"
    ff = (font_family or "sans").lower()
    if ff not in ("serif", "sans", "mono"):
        ff = "sans"

    if script == "Taml":
        ui = tamil_readable_system_font()
        if ui is not None:
            return ui
        log.warning(
            "No Latha / system Tamil UI font found (set BHASHINI_TAMIL_FONT_FILE); "
            "using Noto Serif Tamil for PDF.",
        )
        folder = "NotoSerifTamil"
        suffixes = _noto_weight_suffix_order(w)
        b = _NOTO_FONTS_BASE
        tamil_candidates: list[tuple[str, str]] = []
        for suf in suffixes:
            fname = f"{folder}-{suf}.ttf"
            tamil_candidates.append((fname, f"{b}/{folder}/{fname}"))
        try:
            return _download_first_available(tamil_candidates)
        except RuntimeError:
            return font_for_iso(iso)

    folder = _pdf_font_noto_folder(script, ff)
    suffixes = _noto_weight_suffix_order(w)
    b = _NOTO_FONTS_BASE
    candidates: list[tuple[str, str]] = []
    for suf in suffixes:
        fname = f"{folder}-{suf}.ttf"
        candidates.append((fname, f"{b}/{folder}/{fname}"))

    try:
        return _download_first_available(candidates)
    except RuntimeError:
        log.warning(
            "PDF font fallback for script=%s family=%s weight=%s — using font_for_iso.",
            script,
            ff,
            w,
        )
        return font_for_iso(iso)
