"""PDF reflow path (legacy): new A4-style pages via :class:`fitz.TextWriter`.

Used when ``ocr=True`` (Tesseract paragraphs) so scanned pages can still be
translated. Layout of the original file is **not** preserved — use born-digital
input without ``--ocr`` for layout-preserving translation.
"""

from __future__ import annotations

import logging
from typing import Any

import fitz

from bhashini_translate.fonts import font_for_iso

log = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = "A4"
DEFAULT_FONT_SIZE = 11
DEFAULT_LINE_HEIGHT = 1.35
DEFAULT_MARGIN = 50
DEFAULT_PARA_GAP = 6


def _normalize_block_text(raw: str) -> str:
    lines: list[str] = []
    for line in (raw or "").splitlines():
        w = " ".join(line.split())
        if w:
            lines.append(w)
    return "\n".join(lines)


def _max_font_in_block(page_dict: dict, bbox: tuple[float, float, float, float]) -> float:
    br = fitz.Rect(bbox)
    mx = 0.0
    for b in page_dict.get("blocks", ()):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", ()):
            for sp in line.get("spans", ()):
                r = fitz.Rect(sp["bbox"])
                if r.intersects(br):
                    mx = max(mx, float(sp.get("size") or 0.0))
    return mx


def _output_fontsize(measured: float, body: float) -> float:
    if measured <= 0:
        return body
    if measured >= 18.0:
        return min(22.0, body + 6.0)
    if measured >= 13.5:
        return min(16.0, body + 2.0)
    if measured >= 9.8:
        return body
    return max(8.5, body - 1.5)


def _overflow_join(overflow: tuple | list | None) -> str:
    if not overflow:
        return ""
    parts: list[str] = []
    for item in overflow:
        if isinstance(item, tuple) and item:
            s = str(item[0]).strip()
            if s:
                parts.append(s)
        elif isinstance(item, str) and item.strip():
            parts.append(item.strip())
    return "\n".join(parts).strip()


def extract(
    path: str,
    ocr: bool = False,
    ocr_lang: str = "eng",
    force_ocr: bool = False,
    **opts: Any,
) -> tuple[list[str], dict[str, Any]]:
    """Extract per-page segments for the reflow/OCR rebuild path.

    ``force_ocr`` (when True) always runs Tesseract for every page and ignores
    any digital text in the PDF. This is required for legacy non-Unicode Indic
    fonts (Helvetica/WinAnsiEncoding glyphs that render as Devanagari/Odia/etc).
    """
    doc = fitz.open(path)
    try:
        segments: list[str] = []
        plan: list[tuple[int, int]] = []
        font_sizes: list[float] = []
        body_ref = float(opts.get("body_font_size", DEFAULT_FONT_SIZE))

        for page_idx, page in enumerate(doc):
            page_dict = page.get_text("dict")

            had_text = False
            if not force_ocr:
                blocks = page.get_text("blocks") or []
                blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
                for bi, block in enumerate(blocks):
                    if len(block) < 5:
                        continue
                    text = _normalize_block_text(block[4] or "")
                    if not text:
                        continue
                    segments.append(text)
                    plan.append((page_idx, bi))
                    measured = _max_font_in_block(page_dict, block[:4])
                    font_sizes.append(_output_fontsize(measured, body_ref))
                    had_text = True

            if (force_ocr or not had_text) and (ocr or force_ocr):
                try:
                    import io

                    import pytesseract
                    from PIL import Image

                    pix = page.get_pixmap(dpi=250)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    txt = pytesseract.image_to_string(img, lang=ocr_lang).strip()
                    if txt:
                        for para in [p.strip() for p in txt.split("\n\n") if p.strip()]:
                            segments.append(
                                "\n".join(" ".join(x.split()) for x in para.splitlines() if x.strip())
                            )
                            plan.append((page_idx, -1))
                            font_sizes.append(body_ref)
                except Exception as e:
                    log.warning("OCR failed on page %d: %s", page_idx + 1, e)

        n_pages = len(doc)
        return segments, {
            "mode": "reflow",
            "plan": plan,
            "n_pages": n_pages,
            "src_path": path,
            "font_sizes": font_sizes,
            "body_font_size": body_ref,
        }
    finally:
        doc.close()


def rebuild(translated: list[str], context: dict[str, Any]) -> bytes:
    plan = context["plan"]
    n_pages = context["n_pages"]
    target_lang = context.get("target_lang", "en")

    font_path = str(font_for_iso(target_lang))

    page_size = context.get("page_size", DEFAULT_PAGE_SIZE)
    font_size = float(context.get("font_size", DEFAULT_FONT_SIZE))
    margin = float(context.get("margin", DEFAULT_MARGIN))
    para_gap = float(context.get("para_gap", DEFAULT_PARA_GAP))

    page_rect = fitz.paper_rect(page_size)
    page_w, page_h = page_rect.width, page_rect.height
    text_w = page_w - 2 * margin

    out = fitz.open()

    by_page: dict[int, list[str]] = {}
    by_page_fs: dict[int, list[float]] = {}
    font_sizes_ctx = context.get("font_sizes") or []
    if len(font_sizes_ctx) != len(plan):
        if font_sizes_ctx:
            log.warning(
                "PDF font_sizes (%d) != plan (%d); using body size.",
                len(font_sizes_ctx),
                len(plan),
            )
        font_sizes_ctx = [font_size] * len(plan)

    for (src_page, _), tr, fs in zip(plan, translated, font_sizes_ctx):
        by_page.setdefault(src_page, []).append(tr)
        by_page_fs.setdefault(src_page, []).append(float(fs))

    primary = fitz.Font(fontfile=font_path)
    if not primary.is_writable:
        raise RuntimeError(f"PDF font is not usable with MuPDF TextWriter: {font_path!r}")

    def new_page():
        return out.new_page(width=page_w, height=page_h)

    cur_page = None
    cur_y = margin

    def ensure_page():
        nonlocal cur_page, cur_y
        if cur_page is None:
            cur_page = new_page()
            cur_y = margin

    def page_break():
        nonlocal cur_page, cur_y
        cur_page = new_page()
        cur_y = margin

    for src_page in range(n_pages):
        paras = by_page.get(src_page, [])
        fs_list = by_page_fs.get(src_page, [])
        if not paras:
            continue
        if cur_page is not None:
            page_break()
        else:
            ensure_page()

        for para, pfs in zip(paras, fs_list or [font_size] * len(paras)):
            pending = para
            gap_after = para_gap if pfs >= font_size - 0.6 else para_gap * 0.65
            while pending:
                rect = fitz.Rect(margin, cur_y, margin + text_w, page_h - margin)
                if rect.height < pfs * 2:
                    page_break()
                    continue

                align = (
                    fitz.TEXT_ALIGN_JUSTIFY if pfs <= font_size + 0.05 else fitz.TEXT_ALIGN_LEFT
                )

                tw = fitz.TextWriter(cur_page.rect)
                overflow = tw.fill_textbox(
                    rect,
                    pending,
                    font=primary,
                    fontsize=pfs,
                    lineheight=DEFAULT_LINE_HEIGHT,
                    align=align,
                )
                tw.write_text(cur_page)

                if tw.text_rect.is_empty:
                    page_break()
                    continue

                cur_y = float(tw.last_point.y) + gap_after
                rest = _overflow_join(overflow)
                if not rest:
                    break
                pending = rest

    if cur_page is None:
        ensure_page()

    return out.tobytes()
