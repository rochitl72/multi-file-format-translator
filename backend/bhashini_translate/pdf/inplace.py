"""Layout-preserving PDF translation (born-digital).

Opens the source PDF, removes only **text** inside each extracted line's bbox via
redaction (graphics and images are left intact), then draws translated text into
the same region with a fitted font size so tables, rules, and figures stay
aligned with the original design.
"""

from __future__ import annotations

import html
import logging
import os
from pathlib import Path
from typing import Any

import fitz

from bhashini_translate.fonts import pdf_font_for_style

from .font_mapping import classify_source_fonts, span_flags_or, unique_span_fonts

log = logging.getLogger(__name__)

# Nominal pt size → minimum line-box height (px) so Indic/Arabic ascenders & matras do not collide.
_INDIC_ISOS = {
    "hi",
    "ta",
    "te",
    "bn",
    "mr",
    "gu",
    "kn",
    "ml",
    "pa",
    "or",
    "as",
    "ur",
    "ne",
    "sd",
    "kok",
    "mni",
    "brx",
    "doi",
    "sat",
    "ks",
    "mai",
    "raj",
    "gom",
    "sa",
}


def _is_indic_lang(lang: str) -> bool:
    code = (lang or "en").lower().replace("_", "-").split("-")[0]
    return code in _INDIC_ISOS


def _shrink_fs_for_width(
    font: fitz.Font,
    text: str,
    fs: float,
    max_width: float,
    *,
    width_slack: float = 0.988,
    floor_fs: float = 2.8,
) -> float:
    """Scale ``fs`` down until ``font.text_length`` fits ``max_width`` (Indic expansion)."""
    if max_width < 2 or not (text or "").strip():
        return float(fs)
    fs = float(fs)
    floor_fs = max(2.5, float(floor_fs))
    for _ in range(14):
        if fs < floor_fs:
            return floor_fs
        try:
            w = float(font.text_length(text, fs))
        except Exception:
            break
        if w <= max_width * width_slack:
            return fs
        scale = (max_width * width_slack) / max(w, 1e-3)
        fs *= scale
    return max(floor_fs, fs)


def _em_box_ratio(lang: str, nominal_fs: float) -> float:
    """Vertical tightness: lower → allow closer line packing; headings get Latin-like ratios."""
    code = (lang or "en").lower().replace("_", "-").split("-")[0]
    if code in _INDIC_ISOS:
        # Tamil glyphs + matras need more vertical room than Latin; avoids
        # “squashed” two-column body next to English IEEE templates.
        base = 1.58 if code == "ta" else 1.46
        if nominal_fs >= 20.0:
            return max(1.18, base - 0.26)
        if nominal_fs >= 14.0:
            return max(1.22, base - 0.16)
        return base
    if code in {"ar", "fa", "he"}:
        return 1.42
    return 1.22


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


def _sort_blocks_reading_order(blocks: list[dict]) -> list[dict]:
    text_blocks = [b for b in blocks if b.get("type") == 0]
    text_blocks.sort(key=lambda b: (round(b["bbox"][1], 2), round(b["bbox"][0], 2)))
    return text_blocks


def _line_text(spans: list[dict]) -> str:
    return "".join((s.get("text") or "") for s in spans)


def _line_fontsize(spans: list[dict], body: float) -> float:
    sizes = [float(s["size"]) for s in spans if s.get("size")]
    return max(sizes) if sizes else body


def _infer_h_align(line_bbox: tuple, block_bbox: tuple | None) -> str:
    """Guess horizontal alignment from line vs block geometry (tables, headers)."""
    if not block_bbox or len(block_bbox) < 4 or len(line_bbox) < 4:
        return "left"
    lx0, _ly0, lx1, _ly1 = (float(line_bbox[0]), float(line_bbox[1]), float(line_bbox[2]), float(line_bbox[3]))
    bx0, _by0, bx1, _by1 = (
        float(block_bbox[0]),
        float(block_bbox[1]),
        float(block_bbox[2]),
        float(block_bbox[3]),
    )
    bw = bx1 - bx0
    if bw < 4.0:
        return "left"
    line_w = lx1 - lx0
    mid_line = 0.5 * (lx0 + lx1)
    mid_block = 0.5 * (bx0 + bx1)
    tol = max(1.5, 0.035 * bw)
    if abs(mid_line - mid_block) <= tol:
        return "center"
    if line_w >= bw * 0.92:
        return "left"
    if lx1 >= bx1 - max(1.0, 0.02 * bw) and lx0 > bx0 + 0.12 * bw:
        return "right"
    return "left"


def _infer_v_center(line_bbox: tuple, nominal_fs: float) -> bool:
    """True when the PDF line box is taller than one text line (e.g. table cell)."""
    if len(line_bbox) < 4:
        return False
    fs = max(3.0, float(nominal_fs))
    h = float(line_bbox[3]) - float(line_bbox[1])
    return h > fs * 1.26


def save_compact(doc: "fitz.Document") -> bytes:
    """Serialise ``doc`` without the per-text-box font duplication.

    Every ``insert_htmlbox`` call embeds its own copy of the font, so a page
    with hundreds of lines used to balloon (471 KB in -> 42 MB out).
    ``garbage=4`` merges the identical copies into one (4.9 MB -> 1.2 MB on
    the sample). Font subsetting would only shave ~50 KB more and needs an
    extra dependency, so it is not used.
    """
    return doc.tobytes(garbage=4, deflate=True, clean=True)


def paragraphs_enabled(opts: dict[str, Any] | None = None) -> bool:
    """Paragraph-level segments (default on). Off: ``BHASHINI_PDF_PARAGRAPHS=0``
    or ``opts['paragraphs']=False`` -> the original one-segment-per-line mode."""
    if opts and "paragraphs" in opts:
        return bool(opts["paragraphs"])
    return os.environ.get("BHASHINI_PDF_PARAGRAPHS", "1") != "0"


def _continues(prev: dict[str, Any], cur: dict[str, Any], block_w: float) -> bool:
    """True when ``cur`` is the next wrapped line of the same paragraph as ``prev``.

    Conservative on purpose: a wrong merge garbles layout, a missed merge only
    costs a little translation context. All must hold: similar font size, tight
    regular line spacing, left edges aligned (first-line indent allowed on the
    first line), and the previous line was *full* (a wrapped line, not the
    end of a paragraph, heading, list item or table cell).
    """
    fs = max(prev["fs"], 1.0)
    if abs(prev["fs"] - cur["fs"]) > 0.6:
        return False
    # h_align is deliberately not consulted: a ragged-right paragraph's short
    # lines look "centered" to the per-line heuristic. Equal left edges (below)
    # are the real signal.
    pb, cb = prev["bbox"], cur["bbox"]
    gap = cb[1] - pb[3]
    if gap < -0.35 * fs or gap > 0.55 * fs:
        return False
    indent_ok = prev["n"] == 1 and (cb[0] - pb[0]) < 0 and (pb[0] - cb[0]) <= 2.5 * fs
    if abs(cb[0] - pb[0]) > 0.6 * fs and not indent_ok:
        # allow the *first* line to be indented relative to the following ones
        if not (prev["n"] == 1 and 0 < (pb[0] - cb[0]) <= 2.5 * fs):
            return False
    if block_w > 0 and (pb[2] - pb[0]) < 0.82 * block_w:
        return False
    if prev["font_family"] != cur["font_family"] or prev["font_weight"] != cur["font_weight"]:
        return False
    return True


def _join_lines(prev_text: str, next_text: str) -> str:
    a, b = prev_text.rstrip(), next_text.lstrip()
    if a.endswith("-") and len(a) > 1 and a[-2].isalpha() and b[:1].islower():
        return a[:-1] + b  # de-hyphenate a word broken across lines
    return a + " " + b


def extract(path: str, **opts: Any) -> tuple[list[str], dict[str, Any]]:
    """Segments in reading order: paragraphs (default) or single lines."""
    body_ref = float(opts.get("body_font_size", 11.0))
    use_paras = paragraphs_enabled(opts)
    doc = fitz.open(path)
    try:
        n_pages = len(doc)
        segments: list[str] = []
        plan: list[dict[str, Any]] = []

        for page_idx, page in enumerate(doc):
            page_dict = page.get_text("dict")
            blocks = page_dict.get("blocks") or ()
            for block in _sort_blocks_reading_order(list(blocks)):
                bb = block.get("bbox")
                block_bbox: tuple | None = None
                if bb and len(bb) >= 4:
                    block_bbox = tuple(float(x) for x in bb[:4])
                block_w = (block_bbox[2] - block_bbox[0]) if block_bbox else 0.0
                items: list[dict[str, Any]] = []
                for line in block.get("lines") or ():
                    spans = line.get("spans") or ()
                    if not spans:
                        continue
                    text = _line_text(spans)
                    if not text.strip():
                        continue
                    bbox = tuple(float(x) for x in line["bbox"])
                    fs = _line_fontsize(spans, body_ref)
                    src_fonts = unique_span_fonts(spans)
                    f_or = span_flags_or(spans)
                    font_family, font_weight = classify_source_fonts(
                        src_fonts, f_or, fs, text
                    )
                    h_align = _infer_h_align(bbox, block_bbox)
                    cur = {
                        "text": text,
                        "bbox": bbox,
                        "fs": fs,
                        "n": 1,
                        "h_align": h_align,
                        "font_family": font_family,
                        "font_weight": font_weight,
                        "entry": {
                            "page": page_idx,
                            "bbox": bbox,
                            "fontsize": fs,
                            "color": spans[0].get("color"),
                            "flags": int(spans[0].get("flags") or 0),
                            "source_fonts": src_fonts,
                            "source_flags_or": f_or,
                            "font_family": font_family,
                            "font_weight": font_weight,
                            "h_align": h_align,
                            "v_center": _infer_v_center(bbox, fs),
                            "n_lines": 1,
                        },
                    }
                    if use_paras and items and _continues(items[-1], cur, block_w):
                        last = items[-1]
                        last["text"] = _join_lines(last["text"], text)
                        lb = last["bbox"]
                        last["bbox"] = (
                            min(lb[0], bbox[0]), min(lb[1], bbox[1]),
                            max(lb[2], bbox[2]), max(lb[3], bbox[3]),
                        )
                        last["n"] += 1
                        e = last["entry"]
                        e["bbox"] = last["bbox"]
                        e["n_lines"] = last["n"]
                        e["v_center"] = False
                        e["h_align"] = "left"
                    else:
                        items.append(cur)
                for it in items:
                    segments.append(it["text"])
                    plan.append(it["entry"])

        return segments, {
            "mode": "inplace",
            "src_path": path,
            "plan": plan,
            "n_pages": n_pages,
            "paragraphs": use_paras,
        }
    finally:
        doc.close()


def _html_indic_fragment(text: str) -> str:
    """Escape for Story/HTML; preserve line breaks inside one PDF line box."""
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    inner = "<br/>".join(html.escape(p) for p in parts)
    return f"<p>{inner}</p>"


def _fit_write_line_htmlbox(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    font_path: Path,
    nominal: float,
    min_fs: float,
    *,
    usable_h: float,
    tight_row: bool,
    target_lang: str,
    right_to_left: bool,
    pdf_fit: str,
    h_align: str = "left",
    v_center: bool = False,
) -> None:
    """Render Indic text via Story + HarfBuzz (``insert_htmlbox``).

    ``TextWriter.fill_textbox`` does **not** shape complex scripts — Tamil/Devanagari
    etc. show dotted circles and wrong clusters. ``insert_htmlbox`` uses HarfBuzz.

    **Font size:** use the PDF line's **nominal** point size first (``scale_low=1``)
    so output matches the source document; shrink only if the box cannot fit.
    """
    font_path = font_path.resolve()
    fname = font_path.name.replace("'", "\\'")
    arch = fitz.Archive(str(font_path.parent))

    ta_code = (target_lang or "").lower().replace("_", "-").split("-")[0] == "ta"
    lh_floor = 1.12 if ta_code else 1.05

    def line_height_em(fs_try: float) -> float:
        # One extracted PDF line → keep line-height tight so ``font-size: Npt`` matches source.
        lh = max(lh_floor, min(1.22, usable_h / max(fs_try * 1.04, 1e-6)))
        if tight_row:
            lh = max(1.02, min(lh, usable_h / max(fs_try * 1.01, 1e-6)))
        return lh

    direction = "rtl" if right_to_left else "ltr"
    bidi = "embed" if right_to_left else "normal"
    html_body = _html_indic_fragment(text)

    primary = (h_align or "left").strip().lower()
    if primary not in ("left", "center", "right"):
        primary = "left"
    align_order: list[str] = []
    for a in (primary, "left", "center", "right"):
        if a not in align_order:
            align_order.append(a)

    def try_box(fs_try: float, align: str, scale_low: float) -> tuple[float, float]:
        lh = line_height_em(fs_try)
        ta = align if align in ("left", "center", "right", "justify") else "left"
        face = f"@font-face {{ font-family: bhashini_shaped; src: url('{fname}'); }}\n"
        p_css = (
            f"p {{ margin: 0; width: 100%; box-sizing: border-box; font-family: bhashini_shaped, serif; "
            f"font-size: {fs_try:.2f}pt; line-height: {lh:.3f}; text-align: {ta}; "
            f"direction: {direction}; unicode-bidi: {bidi}; }}\n"
        )
        if v_center:
            css = (
                face
                + "html, body { height: 100%; margin: 0; padding: 0; }\n"
                + "body { box-sizing: border-box; display: flex; flex-direction: column; "
                + "justify-content: center; align-items: stretch; min-height: 100%; "
                + f"direction: {direction}; unicode-bidi: {bidi}; }}\n"
                + p_css
            )
        else:
            css = face + "body { margin: 0; padding: 0; }\n" + p_css
        return page.insert_htmlbox(
            rect,
            html_body,
            css=css,
            archive=arch,
            scale_low=scale_low,
            overlay=True,
        )

    gentle = (pdf_fit or "standard").strip().lower() in ("gentle", "preserve", "preserve_size")
    # Prefer exact source pt size; only allow Story down-scale after softer attempts.
    scale_sequence = (1.0, 0.97, 0.94, 0.88) if gentle else (1.0, 0.96, 0.90, 0.82, 0.0)

    fs_try = float(max(min_fs, nominal))
    for scale_sl in scale_sequence:
        for al in align_order:
            spare, _sc = try_box(fs_try, al, scale_sl)
            if spare >= 0:
                return

    while fs_try > min_fs + 1e-6:
        fs_try = max(min_fs, fs_try - 0.22)
        for scale_sl in (1.0, 0.0):
            for al in align_order:
                spare, _sc = try_box(fs_try, al, scale_sl)
                if spare >= 0:
                    return

    if _is_indic_lang(target_lang) and " " in text.strip() and primary == "left":
        fsj = float(max(min_fs, nominal))
        for _ in range(28):
            if fsj < min_fs:
                break
            for scale_sl in (1.0, 0.0):
                spare, _s = try_box(fsj, "justify", scale_sl)
                if spare >= 0:
                    return
            fsj -= 0.2

    spare, _sc = try_box(min_fs, primary, 0.0)
    if spare < 0:
        log.warning("PDF inplace (shaped): could not fit text: %r", text[:40])


def _fit_write_line_textwriter(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    font: fitz.Font,
    fs: float,
    fs_cap_h: float,
    min_fs: float,
    *,
    usable_h: float,
    tight_row: bool,
    target_lang: str,
    right_to_left: bool,
    pdf_fit: str,
) -> None:
    """Latin and other simple scripts: legacy TextWriter path."""
    align_left = fitz.TEXT_ALIGN_LEFT

    ta_code = (target_lang or "").lower().replace("_", "-").split("-")[0] == "ta"
    lh_floor = 1.12 if ta_code else 1.05

    def attempt(align: int, fs_try: float) -> tuple[bool, fitz.TextWriter | None, tuple | list | None]:
        lineheight = max(lh_floor, min(1.72, usable_h / max(fs_try * 1.06, 1e-6)))
        if tight_row:
            lineheight = max(1.02, min(lineheight, usable_h / max(fs_try * 1.02, 1e-6)))
        tw = fitz.TextWriter(page.rect)
        try:
            ov = tw.fill_textbox(
                rect,
                text,
                font=font,
                fontsize=fs_try,
                lineheight=lineheight,
                align=align,
                right_to_left=right_to_left,
            )
        except ValueError:
            return False, None, None
        return True, tw, ov

    fs_cur = float(min(fs, fs_cap_h))
    while fs_cur >= min_fs:
        ok, tw, ov = attempt(align_left, fs_cur)
        if not ok:
            fs_cur -= 0.45
            continue
        if not ov:
            tw.write_text(page)
            return
        rest = _overflow_join(ov)
        if not rest:
            tw.write_text(page)
            return
        fs_cur -= 0.35

    fs_cur = min_fs
    ok, tw, ov = attempt(align_left, fs_cur)
    if ok and tw is not None:
        try:
            if ov:
                log.debug("PDF inplace: clipping overflow at min font: %r", text[:50])
            tw.write_text(page)
        except Exception:
            log.warning("PDF inplace: could not write text: %r", text[:40])


def _fit_write_line(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    font: fitz.Font,
    font_path: Path,
    max_fs: float,
    *,
    target_lang: str,
    right_to_left: bool,
    pdf_fit: str = "standard",
    h_align: str = "left",
    v_center: bool = False,
) -> None:
    """Shrink font until glyphs fit the line box vertically and text fits horizontally."""
    if not text.strip():
        return
    if rect.width < 2 or rect.height < 2:
        return

    gentle = (pdf_fit or "standard").strip().lower() in ("gentle", "preserve", "preserve_size")
    width_slack = 0.996 if gentle else 0.988

    nominal = float(max_fs)
    em = _em_box_ratio(target_lang, nominal)
    tight_row = rect.height < nominal * 1.35 or rect.height < 11.0
    vpad = 0.45 if nominal >= 18.0 else (0.55 if tight_row else (0.85 if em > 1.35 else 0.65))
    if gentle and nominal >= 14.0:
        vpad *= 0.92
    if em > 1.3 and nominal < 18.0 and not tight_row:
        vpad = max(vpad, 0.95)
    usable_h = max(2.0, rect.height - 2 * vpad)
    fs_cap_h = min(nominal, max(2.8, usable_h / em))
    shrink_floor = 3.05 if gentle else 2.8
    min_fs = (3.05 if gentle else 2.8) if tight_row else (3.45 if gentle else 3.2)

    if _is_indic_lang(target_lang):
        # Match source PDF point size: HarfBuzz path must not use TextWriter width
        # heuristics (they undershoot Tamil and shrink too early).
        _fit_write_line_htmlbox(
            page,
            rect,
            text,
            font_path,
            nominal=nominal,
            min_fs=min_fs,
            usable_h=usable_h,
            tight_row=tight_row,
            target_lang=target_lang,
            right_to_left=right_to_left,
            pdf_fit=pdf_fit,
            h_align=h_align,
            v_center=v_center,
        )
        return

    fs = _shrink_fs_for_width(
        font,
        text,
        fs_cap_h,
        rect.width,
        width_slack=width_slack,
        floor_fs=shrink_floor,
    )

    _fit_write_line_textwriter(
        page,
        rect,
        text,
        font,
        fs,
        fs_cap_h,
        min_fs,
        usable_h=usable_h,
        tight_row=tight_row,
        target_lang=target_lang,
        right_to_left=right_to_left,
        pdf_fit=pdf_fit,
    )


def rebuild(translated: list[str], context: dict[str, Any]) -> bytes:
    if len(translated) != len(context.get("plan") or ()):
        raise ValueError(
            f"inplace PDF: translated count {len(translated)} != plan {len(context.get('plan'))}"
        )

    src_path = context["src_path"]
    plan: list[dict[str, Any]] = context["plan"]
    target_lang = context.get("target_lang", "en")
    right_to_left = target_lang.lower() in {"ur", "urd", "ur_pk"}
    pdf_fit = str(context.get("pdf_fit") or "standard")

    font_cache: dict[tuple[str, str, str], tuple[fitz.Font, Path]] = {}

    def _font_bundle(family: str, weight: str) -> tuple[fitz.Font, Path]:
        key = (target_lang, family, weight)
        if key not in font_cache:
            p = pdf_font_for_style(
                target_lang,
                family,
                weight,
                tamil_pdf_font=None,
            )
            path = Path(p).resolve()
            f = fitz.Font(fontfile=str(path))
            if not f.is_writable and not _is_indic_lang(target_lang):
                raise RuntimeError(f"PDF font is not usable with MuPDF TextWriter: {p!r}")
            font_cache[key] = (f, path)
        return font_cache[key]

    doc = fitz.open(src_path)
    try:
        by_page: dict[int, list[tuple[dict[str, Any], str]]] = {}
        for item, tr in zip(plan, translated):
            by_page.setdefault(int(item["page"]), []).append((item, tr))

        from bhashini_translate import progress

        n_pages = len(doc)
        progress.tick("rebuild", 0, n_pages)
        for page_idx in range(n_pages):
            progress.tick("rebuild", page_idx + 1, n_pages)
            items = by_page.get(page_idx)
            if not items:
                continue
            page = doc[page_idx]

            for item, _ in items:
                bbox = item["bbox"]
                r = fitz.Rect(bbox)
                # Tight inset reduces wiping adjacent column / table rules when lines are dense.
                r += (-0.22, -0.55, 0.22, 0.55)
                r &= page.rect
                page.add_redact_annot(r, fill=(1, 1, 1), cross_out=False)

            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                text=0,
            )

            for item, tr in items:
                bbox = item["bbox"]
                inner = fitz.Rect(bbox) + (0.12, 0.22, -0.12, -0.22)
                inner &= page.rect
                if inner.width < 2 or inner.height < 2:
                    continue
                fs = float(item["fontsize"])
                fam = str(item.get("font_family") or "sans")
                w = str(item.get("font_weight") or "regular")
                font, fp = _font_bundle(fam, w)
                _fit_write_line(
                    page,
                    inner,
                    tr,
                    font,
                    fp,
                    fs,
                    target_lang=target_lang,
                    right_to_left=right_to_left,
                    pdf_fit=pdf_fit,
                    h_align=str(item.get("h_align") or "left"),
                    v_center=bool(item.get("v_center")),
                )

        progress.finish("rebuild")
        progress.start("save")
        return save_compact(doc)
    finally:
        doc.close()
