"""Page profiler: decide, per document, whether to trust the PDF's digital text.

Replaces the user-facing "Enable OCR / OCR all languages / Force OCR" toggles.
Each page is measured (real text characters, share of the page covered by
images, whether the text is actually in the source script) and the document
is routed to either the digital in-place path or the OCR overlay path.

Decision rules (conservative: OCR costs time and can add errors, so it is
only chosen when the digital text is clearly unusable):

* ``scanned``    — at least half the pages have almost no text and are mostly
                   covered by an image  -> OCR
* ``legacy_font``— source is a non-Latin script, there is plenty of text, but
                   (almost) none of it is in that script's Unicode block
                   (legacy non-Unicode Indic fonts) -> OCR
* ``digital``    — otherwise -> keep the digital text
* ``empty``      — no text and no images: nothing to translate
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

MIN_CHARS_TEXT_PAGE = 20  # fewer real characters than this = "no usable text"
IMAGE_COVER_SCANNED = 0.5  # image area / page area above this = image-dominated


@dataclass
class PageProfile:
    index: int
    chars: int
    image_cover: float
    script_chars: int = 0

    @property
    def has_text(self) -> bool:
        return self.chars >= MIN_CHARS_TEXT_PAGE

    @property
    def image_dominated(self) -> bool:
        return self.image_cover >= IMAGE_COVER_SCANNED


@dataclass
class Profile:
    decision: str  # "digital" | "ocr" | "empty"
    reason: str
    pages: list[PageProfile] = field(default_factory=list)
    corrupt_ratio: float = 0.0  # share of source-script words containing impossible characters
    sample_text: str = ""  # text of the first pages, for the language check

    @property
    def use_ocr(self) -> bool:
        return self.decision == "ocr"

    def summary(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "pages": len(self.pages),
            "text_pages": sum(p.has_text for p in self.pages),
            "corrupt_ratio": round(self.corrupt_ratio, 3),
        }


def _image_cover(page: Any) -> float:
    area = max(1.0, float(page.rect.width * page.rect.height))
    covered = 0.0
    try:
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            covered += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    except Exception:
        return 0.0
    return min(1.0, covered / area)


CORRUPT_RATIO_OCR = 0.15  # >15 % damaged words: the text layer is not trustworthy


def corrupt_ratio(text: str, script: str) -> float:
    """Share of words in ``script`` that contain characters that cannot occur in it.

    Broken font maps (a common PDF problem) turn some Indic glyphs into
    control codes, Latin-1 symbols or stray capital letters *inside* a word,
    e.g. ``கட்¹ப்பாட்·ற்கான``. Words are only counted when they contain at
    least one real character of the script, so plain English words are ignored.
    """
    from bhashini_translate.languages import SCRIPT_UNICODE_RANGES

    ranges = SCRIPT_UNICODE_RANGES.get(script)
    if not ranges:
        return 0.0

    def in_script(c: str) -> bool:
        o = ord(c)
        return any(lo <= o <= hi for lo, hi in ranges)

    words = bad = 0
    for tok in text.split():
        if not any(in_script(c) for c in tok):
            continue
        words += 1
        inner = tok[1:-1]
        if any(0x80 <= ord(c) <= 0x24F for c in tok) or any(c.isascii() and c.isalpha() for c in inner):
            bad += 1
    return bad / words if words else 0.0


def profile_pdf(path: str, src_lang: str | None = None) -> Profile:
    import fitz

    from bhashini_translate.languages import has_script_chars, iso_to_script, normalize_lang

    script = ""
    if src_lang:
        try:
            iso = normalize_lang(src_lang)
            if iso != "en":
                script = iso_to_script(iso)
        except Exception:
            script = ""
    non_latin = bool(script) and script != "Latn"

    pages: list[PageProfile] = []
    sample: list[str] = []
    doc = fitz.open(path)
    try:
        for i, page in enumerate(doc):
            text = page.get_text("text") or ""
            chars = sum(1 for c in text if not c.isspace())
            pages.append(PageProfile(index=i, chars=chars, image_cover=_image_cover(page)))
            if len(sample) < 20 and text.strip():
                sample.append(text)
    finally:
        doc.close()

    if not pages:
        return Profile("empty", "document has no pages", pages)
    sample_text = "\n".join(sample)

    text_pages = [p for p in pages if p.has_text]
    scanned = [p for p in pages if not p.has_text and p.image_dominated]

    if not text_pages and not scanned:
        if all(p.chars == 0 and p.image_cover == 0 for p in pages):
            return Profile("empty", "no text and no images found", pages)
        # Some stray glyphs but nothing usable: let OCR try.
        return Profile("ocr", "no usable digital text", pages)
    if len(scanned) * 2 >= len(pages):
        return Profile(
            "ocr", f"{len(scanned)} of {len(pages)} pages are scanned images", pages
        )
    if non_latin and text_pages and not has_script_chars("\n".join(sample), script, min_count=3):
        return Profile(
            "ocr", f"text is not Unicode {script} (legacy font); OCR needed", pages
        )
    ratio = corrupt_ratio("\n".join(sample), script) if non_latin else 0.0
    if ratio >= CORRUPT_RATIO_OCR:
        return Profile(
            "ocr",
            f"{ratio:.0%} of the {script} words contain damaged characters (broken font map); OCR needed",
            pages,
            corrupt_ratio=ratio,
            sample_text=sample_text,
        )
    return Profile("digital", "pages contain real text", pages, corrupt_ratio=ratio, sample_text=sample_text)
