"""Layout-preserving OCR rebuild (overlay).

Strategy
--------
For scanned and legacy-font PDFs we want a translated document that *looks*
like the source: signatures, stamps, seals, logos, ruled lines, table
borders, page numbers, and approximate text positions all preserved.

Approach:

1. **Background = original page rendered as a JPEG.** That image carries
   all non-text content for free (signatures, photos, table lines, etc.).
2. **OCR with bounding boxes** (`_tesseract_backend.image_to_data`, which
   drives tesserocr in-process) gives word positions, confidences, and
   real block/paragraph/line hierarchy. We group words into visual lines
   and lines into paragraphs by clustering Y-coordinates and Tesseract's
   block/par grouping.
3. **Whiteout** each detected text region on the background image (with
   generous padding) so the original glyphs do not bleed through.
4. **Overlay translated text** in the same bounding boxes, using a font
   that covers the target script. We:
   - Detect alignment (center / right / justified / left) per paragraph.
   - Detect heading vs body from relative font height.
   - Choose a font size matched to the source line height, then shrink to
     fit the box if the translation is longer.
5. **Cache OCR results** per (path, mtime, ocr_lang) so the pipeline's
   second extract call (used for rebuild context) doesn't pay the OCR
   cost twice.
"""

from __future__ import annotations

import io
import logging
import os
import threading
from typing import Any

import fitz

log = logging.getLogger(__name__)


# Rendering / OCR knobs ----------------------------------------------------

_RENDER_SCALE = 2.5  # supersample for OCR + sharper backdrop
_MIN_CONF = 30  # drop very low-confidence Tesseract words
_MIN_FONT_SIZE = 6.0
_MAX_FONT_SIZE = 48.0
_HEADING_FONT_RATIO = 1.30  # >= 1.3x median body height ⇒ heading

# Layout heuristics ---------------------------------------------------------

_CENTER_TOL = 0.06  # |centre - page_centre| / page_width <= this ⇒ centered
_RIGHT_TOL = 0.06  # (page_width - x1) / page_width <= this ⇒ right-aligned
_LEFT_MARGIN_TOL = 0.06  # x0 / page_width <= this ⇒ likely left-aligned

# Whiteout padding (relative to detected font size in PDF points)
_WHITEOUT_PAD_X = 0.25
_WHITEOUT_PAD_Y = 0.30

# Coloured-ink preservation (signatures, stamps, seals, color logos).
#
# Two-layer protection:
#   1. Any paragraph bbox whose source pixels are more than
#      _SIGNATURE_COLOR_DENSITY coloured is treated as image content
#      (skipped from OCR segments — never translated, never erased).
#   2. Inside every whiteout rectangle we preserve pixels whose
#      saturation exceeds _COLOR_SAT_THRESHOLD, so partial overlap of
#      handwritten ink with printed text leaves the ink visible.
#
# Empirically:
#   - Black/dark-grey printed text on white: max(RGB)-min(RGB) is small;
#     saturation is below ~0.15 even when the ink has a slight blue/red tint.
#   - Real handwritten blue ink / red stamps: saturation > 0.4 and the
#     dominant channel is well above the others.
#   - We also require min(RGB) to be reasonably low (the pixel is ink, not
#     a pale tint) AND max(RGB) reasonably high (not just dirt).
_COLOR_SAT_THRESHOLD = 0.42       # 0..1; pixels above this are "coloured"
_COLOR_CHANNEL_GAP = 45           # dominant channel must exceed others by >= this
_COLOR_VALUE_FLOOR = 70           # max(RGB) >= this (avoid grey noise)
_COLOR_VALUE_CEIL = 245           # min(RGB) <= this (avoid near-white pastels)
# Empirically (see commit notes):
#   - body text bbox: ~0% strong-colour
#   - mixed memo line (printed text + edge of blue ink): ~2-3%
#   - stamp text under a signature flourish: ~7-9%
# A no-pad threshold of 5% cleanly separates stamps from body.
_SIGNATURE_COLOR_DENSITY = 0.05   # >=5% strong-colour ⇒ treat region as image
_SIGNATURE_MIN_AREA_PT = 250.0    # don't apply image-skip to tiny bboxes
_SIGNATURE_PAD_PT = 0.0           # padding dilutes the signal; measure on
                                  # the raw paragraph bbox.

# Per-word coloured-ink filter (avoids translation/preserved-ink duplication).
# A single OCR word whose pixels are mostly coloured (blue stamp number,
# blue date, red seal) is dropped from segments entirely — the preserved
# ink in the rendered background takes its place.
_WORD_COLOR_DENSITY_DROP = 0.30

# Confidence floor for whole paragraphs. If the mean Tesseract confidence
# in a paragraph is below this AND the paragraph has very few words, we
# treat the paragraph as garbled and skip it. The stricter colour-density
# rule handles most stamp text on its own; this conf floor only catches
# completely garbled cases. We keep it low so legitimate short printed
# lines (e.g. "ରାଜ୍ୟପାଳଙ୍କ ଆଦେଶକ୍ରମେ") aren't lost.
_PARAGRAPH_MIN_MEAN_CONF = 45.0

# Translation hallucination detector. If the same token repeats more than
# this many times in a row in the translated string, we treat it as a
# model artefact and truncate the run.
_MAX_TOKEN_REPEAT = 3

# Font-size anomaly. Tesseract sometimes picks up signature flourish
# strokes as "characters" with very tall heights (e.g. 30pt+ on a page
# whose body is 9pt). The resulting "paragraph" is gibberish OCR that
# translates to gibberish English. We reject paragraphs whose median
# word height exceeds this multiple of the page median.
_PARAGRAPH_FONT_MAX_RATIO = 2.4

# Cell-splitting (table / two-column rows / name-value pairs)
#
# A "candidate column boundary" exists between two consecutive words on
# the same OCR line when the horizontal gap exceeds all three of:
#   - _CELL_GAP_LINE_RATIO × the line's median word height
#   - _CELL_GAP_PAGE_RATIO × page width
#   - _CELL_GAP_FLOOR_PT (in PDF points)
#
# To avoid mis-splitting justified body paragraphs (whose last line often
# has a wide trailing gap), we further require:
#   * for a multi-line block: column boundaries must repeat across ≥
#     _CELL_COL_REPEAT_RATIO of the lines at approximately the same X.
#   * each side of a split must contain at least _CELL_MIN_CHARS chars.
_CELL_GAP_LINE_RATIO = 4.5
_CELL_GAP_PAGE_RATIO = 0.08
_CELL_GAP_FLOOR_PT = 18.0
_CELL_MIN_CHARS = 2
_CELL_COL_REPEAT_RATIO = 0.5
_CELL_COL_X_TOL = 0.04   # 4% of page width

# OCR cache ----------------------------------------------------------------

_OCR_CACHE_VERSION = "v8-font-outlier-filter"  # bump to invalidate cached layouts
_OCR_CACHE: dict[tuple[str, str, float, int, str], dict[str, Any]] = {}
_OCR_CACHE_LOCK = threading.Lock()
_OCR_CACHE_MAX = 8


def _cache_key(path: str, ocr_lang: str) -> tuple[str, str, float, int, str]:
    try:
        st = os.stat(path)
        return (
            _OCR_CACHE_VERSION,
            os.path.abspath(path),
            st.st_mtime,
            st.st_size,
            ocr_lang or "",
        )
    except OSError:
        return (_OCR_CACHE_VERSION, os.path.abspath(path), 0.0, 0, ocr_lang or "")


def _safe_int(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Coloured-ink detection (signatures, stamps, seals, colour logos)
# ---------------------------------------------------------------------------

def _build_color_mask(img: Any):
    """Return a boolean HxW mask marking pixels that look like coloured ink.

    A pixel passes the mask only if all of:
      - saturation (HSV) > _COLOR_SAT_THRESHOLD
      - dominant RGB channel exceeds the smallest by >= _COLOR_CHANNEL_GAP
      - max(RGB) >= _COLOR_VALUE_FLOOR  (rejects grey noise/anti-alias)
      - min(RGB) <= _COLOR_VALUE_CEIL   (rejects pale tints near white)

    This combination cleanly separates real handwritten ink / stamps from
    slightly tinted printed text.
    """
    import numpy as np

    arr = np.asarray(img.convert("RGB"), dtype=np.int16)
    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chan_gap = (mx - mn).astype(np.int16)
    sat = np.zeros_like(mx, dtype=np.float32)
    nz = mx > 0
    sat[nz] = chan_gap[nz] / mx[nz]
    mask = (
        (sat > _COLOR_SAT_THRESHOLD)
        & (chan_gap >= _COLOR_CHANNEL_GAP)
        & (mx >= _COLOR_VALUE_FLOOR)
        & (mn <= _COLOR_VALUE_CEIL)
    )
    return mask


def _color_density_in_bbox(
    color_mask,
    bbox: tuple[float, float, float, float],
    scale: float,
    *,
    pad_pt: float = 0.0,
) -> float:
    x0, y0, x1, y1 = bbox
    if pad_pt:
        x0 -= pad_pt
        y0 -= pad_pt
        x1 += pad_pt
        y1 += pad_pt
    h, w = color_mask.shape
    rx0 = max(0, int(x0 * scale))
    ry0 = max(0, int(y0 * scale))
    rx1 = min(w, int(x1 * scale))
    ry1 = min(h, int(y1 * scale))
    if rx1 <= rx0 or ry1 <= ry0:
        return 0.0
    region = color_mask[ry0:ry1, rx0:rx1]
    if region.size == 0:
        return 0.0
    return float(region.sum()) / float(region.size)


def _bbox_area(bbox: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = bbox
    return max(0.0, (x1 - x0)) * max(0.0, (y1 - y0))


# ---------------------------------------------------------------------------
# Per-page OCR layout extraction
# ---------------------------------------------------------------------------

def _ocr_page_layout(
    page: fitz.Page,
    ocr_lang: str,
) -> dict[str, Any]:
    """Run Tesseract on one page and return paragraph-level layout info.

    Returned dict::

        {
            "page_width": float,
            "page_height": float,
            "median_height": float,        # body text height estimate (pt)
            "paragraphs": [
                {
                    "bbox": (x0, y0, x1, y1),
                    "lines": [(text, line_bbox, line_height), ...],
                    "text": "joined paragraph text",
                    "median_height": float,
                    "align": "left" | "center" | "right",
                    "is_heading": bool,
                },
                ...
            ],
        }
    """
    from PIL import Image

    from . import _tesseract_backend

    rect = page.rect
    mat = fitz.Matrix(_RENDER_SCALE, _RENDER_SCALE)
    pix = page.get_pixmap(matrix=mat)
    img = Image.open(io.BytesIO(pix.tobytes("png")))

    page_width = float(rect.width)
    page_height = float(rect.height)

    # Coloured-ink mask used to identify signature / stamp / seal regions
    # and to selectively preserve coloured pixels inside whiteout rects.
    try:
        color_mask = _build_color_mask(img)
    except Exception as e:
        log.debug("Could not build color mask: %s", e)
        color_mask = None

    try:
        # In-process engine with real block/paragraph/line hierarchy — no
        # subprocess, no CLI shim (see _tesseract_backend module docstring).
        data = _tesseract_backend.image_to_data(img, lang=ocr_lang)
    except Exception as e:
        log.warning("OCR (image_to_data) failed on page: %s", e)
        return {
            "page_width": page_width,
            "page_height": page_height,
            "median_height": 11.0,
            "paragraphs": [],
            "color_mask_shape": (
                color_mask.shape if color_mask is not None else None
            ),
        }

    # Collect words ---------------------------------------------------------
    words: list[dict[str, Any]] = []
    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        conf = _safe_int(data["conf"][i])
        if conf < _MIN_CONF:
            continue
        x = float(data["left"][i]) / _RENDER_SCALE
        y = float(data["top"][i]) / _RENDER_SCALE
        w = float(data["width"][i]) / _RENDER_SCALE
        h = float(data["height"][i]) / _RENDER_SCALE

        # Drop words whose pixels are mostly coloured ink. The visual
        # content (blue stamp digits, blue dates, red seals) is kept by
        # the rendered background; we don't want the translator to also
        # spit them out and we don't want them to drive paragraph bbox.
        if color_mask is not None:
            cd = _color_density_in_bbox(
                color_mask, (x, y, x + w, y + h), _RENDER_SCALE,
            )
            if cd >= _WORD_COLOR_DENSITY_DROP:
                continue

        words.append({
            "text": txt,
            "conf": conf,
            "x0": x,
            "y0": y,
            "x1": x + w,
            "y1": y + h,
            "h": h,
            "block": _safe_int(data["block_num"][i]),
            "par": _safe_int(data["par_num"][i]),
            "line": _safe_int(data["line_num"][i]),
        })

    if not words:
        return {
            "page_width": page_width,
            "page_height": page_height,
            "median_height": 11.0,
            "paragraphs": [],
        }

    # Body median height ----------------------------------------------------
    all_h = sorted(w["h"] for w in words)
    median_h = all_h[len(all_h) // 2]

    # Group words by Tesseract paragraph (block, par) -----------------------
    paragraphs_by_key: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for w in words:
        paragraphs_by_key.setdefault((w["block"], w["par"]), []).append(w)

    # Sort paragraphs by top-left position so output flows top-to-bottom.
    keys_sorted = sorted(
        paragraphs_by_key.keys(),
        key=lambda k: (
            round(min(w["y0"] for w in paragraphs_by_key[k]) / max(1.0, median_h)),
            min(w["x0"] for w in paragraphs_by_key[k]),
        ),
    )

    paragraphs: list[dict[str, Any]] = []
    for key in keys_sorted:
        ws = sorted(paragraphs_by_key[key], key=lambda w: (w["line"], w["x0"]))
        # Group words into OCR lines by Tesseract line number.
        lines_by_no: dict[int, list[dict[str, Any]]] = {}
        for w in ws:
            lines_by_no.setdefault(w["line"], []).append(w)

        # ------------------------------------------------------------------
        # Per-line candidate column boundaries.
        # For each OCR line, record gaps that *could* be column boundaries.
        # We do **not** split yet; we first verify the gaps repeat across
        # multiple lines in this block (real tables) or that the block is a
        # single-line row (name/value / date row).
        # ------------------------------------------------------------------
        line_records: list[dict[str, Any]] = []
        for line_no in sorted(lines_by_no.keys()):
            line_words = sorted(lines_by_no[line_no], key=lambda w: w["x0"])
            heights_line = sorted(w["h"] for w in line_words)
            line_h = heights_line[len(heights_line) // 2]
            gap_threshold = max(
                _CELL_GAP_FLOOR_PT,
                line_h * _CELL_GAP_LINE_RATIO,
                page_width * _CELL_GAP_PAGE_RATIO,
            )
            # candidates: list of (left_end_x, right_start_x)
            candidates: list[tuple[float, float]] = []
            for i in range(1, len(line_words)):
                prev = line_words[i - 1]
                w = line_words[i]
                gap = w["x0"] - prev["x1"]
                if gap > gap_threshold:
                    candidates.append((prev["x1"], w["x0"]))
            line_records.append({
                "line_no": line_no,
                "words": line_words,
                "line_h": line_h,
                "candidates": candidates,
            })

        # ------------------------------------------------------------------
        # Decide which candidate column boundaries are "real".
        # ------------------------------------------------------------------
        # For a 1-line block, trust the candidates as-is. Otherwise require
        # the same boundary to appear in ≥_CELL_COL_REPEAT_RATIO of lines.
        # ------------------------------------------------------------------
        if len(line_records) == 1:
            confirmed_boundaries = [
                (a + b) / 2.0 for a, b in line_records[0]["candidates"]
            ]
        else:
            cand_midpoints: list[float] = []
            for rec in line_records:
                cand_midpoints.extend((a + b) / 2.0 for a, b in rec["candidates"])
            # Cluster midpoints with 1-D agglomeration (sorted + greedy).
            cand_midpoints.sort()
            tol = page_width * _CELL_COL_X_TOL
            clusters: list[list[float]] = []
            for x in cand_midpoints:
                if clusters and (x - clusters[-1][-1]) <= tol:
                    clusters[-1].append(x)
                else:
                    clusters.append([x])
            need = max(2, int(round(len(line_records) * _CELL_COL_REPEAT_RATIO)))
            confirmed_boundaries = [
                sum(c) / len(c) for c in clusters if len(c) >= need
            ]
            confirmed_boundaries.sort()

        # ------------------------------------------------------------------
        # Build per-line cells using only the confirmed boundaries.
        # ------------------------------------------------------------------
        per_line_cells: list[list[dict[str, Any]]] = []
        for rec in line_records:
            line_words = rec["words"]
            cells: list[list[dict[str, Any]]] = [[line_words[0]]]
            for i in range(1, len(line_words)):
                prev = line_words[i - 1]
                w = line_words[i]
                mid = (prev["x1"] + w["x0"]) / 2.0
                tol = page_width * _CELL_COL_X_TOL
                crosses_boundary = any(
                    abs(mid - b) <= tol for b in confirmed_boundaries
                )
                if crosses_boundary:
                    cells.append([w])
                else:
                    cells[-1].append(w)

            # Re-merge cells whose either side is too short to be a real
            # column (avoids splitting on a stray punctuation/page-number).
            def _cell_text(cs: list[dict[str, Any]]) -> str:
                return " ".join(c["text"] for c in cs)

            merged = True
            while merged and len(cells) > 1:
                merged = False
                for i in range(len(cells) - 1):
                    left_chars = len(_cell_text(cells[i]).replace(" ", ""))
                    right_chars = len(_cell_text(cells[i + 1]).replace(" ", ""))
                    if left_chars < _CELL_MIN_CHARS or right_chars < _CELL_MIN_CHARS:
                        cells[i:i + 2] = [cells[i] + cells[i + 1]]
                        merged = True
                        break

            cell_records: list[dict[str, Any]] = []
            for cell_words in cells:
                cx0 = min(w["x0"] for w in cell_words)
                cy0 = min(w["y0"] for w in cell_words)
                cx1 = max(w["x1"] for w in cell_words)
                cy1 = max(w["y1"] for w in cell_words)
                ch_list = sorted(w["h"] for w in cell_words)
                ch = ch_list[len(ch_list) // 2]
                cell_records.append({
                    "line": rec["line_no"],
                    "text": _cell_text(cell_words),
                    "bbox": (cx0, cy0, cx1, cy1),
                    "height": ch,
                })
            per_line_cells.append(cell_records)

        # Did *any* line in this Tesseract paragraph have more than one cell?
        has_split = any(len(cells) > 1 for cells in per_line_cells)

        def _alignment_and_heading(
            line_bboxes: list[tuple[float, float, float, float]],
            para_median_h: float,
        ) -> tuple[str, bool]:
            line_centers = [(b[0] + b[2]) / 2 for b in line_bboxes]
            line_x0s = [b[0] for b in line_bboxes]
            line_x1s = [b[2] for b in line_bboxes]
            avg_center = sum(line_centers) / len(line_centers)
            avg_x0 = sum(line_x0s) / len(line_x0s)
            avg_x1 = sum(line_x1s) / len(line_x1s)
            page_center = page_width / 2.0
            n_lines = len(line_bboxes)
            align = "left"
            if (
                abs(avg_center - page_center) <= page_width * _CENTER_TOL
                and n_lines <= 4
            ):
                align = "center"
            elif (
                (page_width - avg_x1) <= page_width * _RIGHT_TOL
                and avg_x0 > page_width * 0.4
            ):
                align = "right"
            is_heading = (
                para_median_h >= median_h * _HEADING_FONT_RATIO and n_lines <= 3
            )
            return align, is_heading

        # Cells produced by the splitter still know which words went
        # into them — but we threw that info away when building cell
        # records. To compute mean-confidence per cell/paragraph we need
        # the words back. Re-derive by looking up words in this Tesseract
        # paragraph using line + x range intersection (cheap, O(words)).
        block_words = ws  # all words in this (block, par) - already filtered

        def _mean_conf_for_bbox(
            bbox: tuple[float, float, float, float],
            line_filter: set[int] | None = None,
        ) -> float:
            x0, y0, x1, y1 = bbox
            confs: list[int] = []
            for w in block_words:
                if line_filter is not None and w["line"] not in line_filter:
                    continue
                # Word lies within (or touches) the bbox horizontally.
                if w["x1"] <= x0 - 0.5 or w["x0"] >= x1 + 0.5:
                    continue
                if w["y1"] <= y0 - 0.5 or w["y0"] >= y1 + 0.5:
                    continue
                confs.append(int(w.get("conf", 0)))
            if not confs:
                return 0.0
            return sum(confs) / float(len(confs))

        if not has_split:
            # Single-column paragraph: keep multi-line grouping so the
            # translation model has full context.
            line_tuples: list[
                tuple[str, tuple[float, float, float, float], float]
            ] = []
            for cells in per_line_cells:
                c = cells[0]
                line_tuples.append((c["text"], c["bbox"], c["height"]))
            para_x0 = min(b[0] for _, b, _ in line_tuples)
            para_y0 = min(b[1] for _, b, _ in line_tuples)
            para_x1 = max(b[2] for _, b, _ in line_tuples)
            para_y1 = max(b[3] for _, b, _ in line_tuples)
            heights = sorted(h for _, _, h in line_tuples)
            para_median_h = heights[len(heights) // 2] if heights else median_h
            align, is_heading = _alignment_and_heading(
                [b for _, b, _ in line_tuples], para_median_h,
            )
            mean_conf = _mean_conf_for_bbox(
                (para_x0, para_y0, para_x1, para_y1),
            )
            paragraphs.append({
                "bbox": (para_x0, para_y0, para_x1, para_y1),
                "lines": line_tuples,
                "text": "\n".join(t for t, _, _ in line_tuples),
                "median_height": para_median_h,
                "align": align,
                "is_heading": is_heading,
                "mean_conf": mean_conf,
            })
        else:
            # Multi-column row(s) - emit one paragraph per cell so each
            # cell gets its own translation + its own bbox. This is the
            # path that preserves tables, two-column signature/date rows,
            # and side-by-side memo annotations.
            for cells in per_line_cells:
                for c in cells:
                    bbox = c["bbox"]
                    align, is_heading = _alignment_and_heading(
                        [bbox], c["height"],
                    )
                    mean_conf = _mean_conf_for_bbox(
                        bbox, line_filter={c["line"]},
                    )
                    paragraphs.append({
                        "bbox": bbox,
                        "lines": [(c["text"], bbox, c["height"])],
                        "text": c["text"],
                        "median_height": c["height"],
                        "align": align,
                        "is_heading": is_heading,
                        "mean_conf": mean_conf,
                    })

    # ---------------------------------------------------------------------
    # Final paragraph filter.
    #
    # We drop a paragraph from the translation list (so it is neither
    # translated NOR whiteout-erased in rebuild) when any of these hold:
    #
    #  (a) The paragraph bbox - expanded by a small pad - has at least
    #      _SIGNATURE_COLOR_DENSITY coloured pixels. The pad makes a
    #      single bright signature flourish also protect the tiny stamp
    #      text directly underneath it ("ଅତିରିକ୍ତ ଶାସନ ସଚିବ" etc.).
    #  (b) Mean Tesseract word confidence in the paragraph is below
    #      _PARAGRAPH_MIN_MEAN_CONF. Translating low-conf OCR just
    #      multiplies garbage; better to preserve the source pixels.
    #
    # Tiny bboxes skip the colour test because thin punctuation can swing
    # density values wildly.
    # ---------------------------------------------------------------------
    if paragraphs:
        kept: list[dict[str, Any]] = []
        for p in paragraphs:
            area = _bbox_area(p["bbox"])
            mean_conf = float(p.get("mean_conf", 0.0))
            para_h = float(p.get("median_height", median_h))
            density = 0.0
            if color_mask is not None:
                density = _color_density_in_bbox(
                    color_mask,
                    p["bbox"],
                    _RENDER_SCALE,
                    pad_pt=_SIGNATURE_PAD_PT,
                )
            drop_color = (
                density >= _SIGNATURE_COLOR_DENSITY
                and area >= _SIGNATURE_MIN_AREA_PT
            )
            drop_conf = mean_conf and mean_conf < _PARAGRAPH_MIN_MEAN_CONF
            drop_font = (
                para_h > 0
                and median_h > 0
                and para_h / median_h > _PARAGRAPH_FONT_MAX_RATIO
            )
            if drop_color or drop_conf or drop_font:
                reason = (
                    "color" if drop_color
                    else "low_conf" if drop_conf
                    else "font_outlier"
                )
                log.debug(
                    "Skipping paragraph bbox=%s density=%.2f mean_conf=%.1f"
                    " para_h=%.1f page_h=%.1f reason=%s",
                    p["bbox"], density, mean_conf, para_h, median_h, reason,
                )
                continue
            kept.append(p)
        paragraphs = kept

    return {
        "page_width": page_width,
        "page_height": page_height,
        "median_height": median_h,
        "paragraphs": paragraphs,
    }


def _get_page_layouts(path: str, ocr_lang: str) -> list[dict[str, Any]]:
    """Cached OCR layout per page."""
    key = _cache_key(path, ocr_lang)
    with _OCR_CACHE_LOCK:
        cached = _OCR_CACHE.get(key)
    if cached is not None:
        return cached["pages"]

    doc = fitz.open(path)
    try:
        from bhashini_translate import progress

        pages_layout: list[dict[str, Any]] = []
        n_pages = len(doc)
        progress.tick("ocr", 0, n_pages)
        for i, page in enumerate(doc, start=1):
            pages_layout.append(_ocr_page_layout(page, ocr_lang))
            progress.tick("ocr", i, n_pages)
    finally:
        doc.close()

    with _OCR_CACHE_LOCK:
        if len(_OCR_CACHE) >= _OCR_CACHE_MAX:
            # Drop an arbitrary old entry.
            _OCR_CACHE.pop(next(iter(_OCR_CACHE)))
        _OCR_CACHE[key] = {"pages": pages_layout}
    return pages_layout


# ---------------------------------------------------------------------------
# Public API: extract / rebuild
# ---------------------------------------------------------------------------

def extract(
    path: str,
    ocr: bool = True,
    ocr_lang: str = "eng",
    force_ocr: bool = True,
    **opts: Any,
) -> tuple[list[str], dict[str, Any]]:
    """OCR each page and produce per-paragraph segments + bboxes (cached)."""
    _ = ocr  # always OCR in this mode
    _ = force_ocr
    _ = opts

    pages_layout = _get_page_layouts(path, ocr_lang)

    segments: list[str] = []
    plan: list[tuple[int, tuple[float, float, float, float]]] = []
    font_sizes: list[float] = []
    aligns: list[str] = []
    is_heading: list[bool] = []
    n_pages = len(pages_layout)

    for page_idx, layout in enumerate(pages_layout):
        for p in layout["paragraphs"]:
            # Paragraph text is joined with spaces for translation. We keep
            # newlines internally so the rebuild can prefer them on overflow.
            text = " ".join(line.replace("\n", " ").strip() for line, _, _ in p["lines"])
            text = " ".join(text.split()).strip()
            if not text:
                continue
            fs = max(_MIN_FONT_SIZE, min(_MAX_FONT_SIZE, p["median_height"] * 0.78))
            segments.append(text)
            plan.append((page_idx, p["bbox"]))
            font_sizes.append(fs)
            aligns.append(p["align"])
            is_heading.append(p["is_heading"])

    ctx = {
        "mode": "ocr_overlay",
        "src_path": path,
        "ocr_lang": ocr_lang,
        "plan": plan,
        "n_pages": n_pages,
        "font_sizes": font_sizes,
        "aligns": aligns,
        "is_heading": is_heading,
    }
    return segments, ctx


def _fitz_align(name: str) -> int:
    return {
        "center": fitz.TEXT_ALIGN_CENTER,
        "right": fitz.TEXT_ALIGN_RIGHT,
        "justify": fitz.TEXT_ALIGN_JUSTIFY,
        "left": fitz.TEXT_ALIGN_LEFT,
    }.get(name, fitz.TEXT_ALIGN_LEFT)


def _dedup_translation(text: str, max_repeat: int = _MAX_TOKEN_REPEAT) -> str:
    """Truncate token-level hallucinations such as ``A A A A A A``.

    NMT models occasionally lock into a repeat loop when fed short or
    low-confidence input. If we leave that in the overlay it dominates
    the page; instead we keep the first ``max_repeat`` occurrences and
    drop the rest of the run.
    """
    if not text:
        return text
    tokens = text.split()
    out: list[str] = []
    streak_token: str | None = None
    streak_count = 0
    for tok in tokens:
        norm = tok.lower().strip(".,;:!?-_/()[]{}\"'")
        if streak_token is not None and norm == streak_token:
            streak_count += 1
            if streak_count > max_repeat:
                continue
        else:
            streak_token = norm
            streak_count = 1
        out.append(tok)
    return " ".join(out)


def _compute_neighbor_bounds(
    items: list[dict[str, Any]],
    page_width: float,
    page_height: float,
    *,
    pad_right: float = 4.0,
    pad_bottom: float = 2.0,
) -> list[tuple[float, float]]:
    """For each item, return (right_limit, bottom_limit) from neighbours.

    Items that overlap vertically (same row) cap each other's right growth;
    items that overlap horizontally (same column) cap each other's down
    growth. This keeps translated cell text from bleeding into the next
    cell of a table or signature row.
    """
    bounds: list[tuple[float, float]] = []
    right_default = max(6.0, page_width - 6.0)
    bottom_default = max(6.0, page_height - 6.0)

    for i, a in enumerate(items):
        ax0, ay0, ax1, ay1 = a["bbox"]
        a_h = max(1.0, ay1 - ay0)
        a_w = max(1.0, ax1 - ax0)

        right_limit = right_default
        bottom_limit = bottom_default

        for j, b in enumerate(items):
            if i == j:
                continue
            bx0, by0, bx1, by1 = b["bbox"]
            b_h = max(1.0, by1 - by0)
            b_w = max(1.0, bx1 - bx0)

            # Same-row neighbour to the right ⇒ caps right growth.
            if bx0 > ax1:
                y_overlap = max(0.0, min(ay1, by1) - max(ay0, by0))
                if y_overlap >= min(a_h, b_h) * 0.35:
                    right_limit = min(right_limit, bx0 - pad_right)

            # Same-column neighbour below ⇒ caps bottom growth.
            if by0 > ay1:
                x_overlap = max(0.0, min(ax1, bx1) - max(ax0, bx0))
                if x_overlap >= min(a_w, b_w) * 0.35:
                    bottom_limit = min(bottom_limit, by0 - pad_bottom)

        bounds.append((right_limit, bottom_limit))
    return bounds


def rebuild(translated: list[str], context: dict[str, Any]) -> bytes:
    """Rebuild PDF: source pages as background, translated overlays in original boxes."""
    import numpy as np
    from PIL import Image

    src_path = context["src_path"]
    plan: list[tuple[int, tuple[float, float, float, float]]] = context["plan"]
    n_pages = int(context["n_pages"])
    font_sizes: list[float] = list(context.get("font_sizes") or [])
    aligns: list[str] = list(context.get("aligns") or [])
    headings: list[bool] = list(context.get("is_heading") or [])
    target_lang = context.get("target_lang", "en")

    if not font_sizes or len(font_sizes) != len(plan):
        font_sizes = [11.0] * len(plan)
    if not aligns or len(aligns) != len(plan):
        aligns = ["left"] * len(plan)
    if not headings or len(headings) != len(plan):
        headings = [False] * len(plan)

    from bhashini_translate.fonts import font_for_iso

    font_path = str(font_for_iso(target_lang))
    primary = fitz.Font(fontfile=font_path)
    if not primary.is_writable:
        raise RuntimeError(
            f"OCR overlay font is not usable with MuPDF TextWriter: {font_path!r}"
        )

    by_page: dict[int, list[dict[str, Any]]] = {}
    for (page_idx, bbox), tr, fs, al, hd in zip(
        plan, translated, font_sizes, aligns, headings,
    ):
        cleaned = _dedup_translation(tr or "")
        by_page.setdefault(page_idx, []).append({
            "bbox": bbox,
            "text": cleaned,
            "fontsize": float(fs),
            "align": al,
            "is_heading": bool(hd),
        })

    src_doc = fitz.open(src_path)
    out = fitz.open()
    try:
        from bhashini_translate import progress

        progress.tick("rebuild", 0, n_pages)
        for page_idx in range(n_pages):
            progress.tick("rebuild", page_idx + 1, n_pages)
            src_page = src_doc[page_idx]
            rect = src_page.rect
            mat = fitz.Matrix(_RENDER_SCALE, _RENDER_SCALE)
            pix = src_page.get_pixmap(matrix=mat)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")

            items = by_page.get(page_idx, [])

            # ---- Selective whiteout -----------------------------------------
            # We do whiteout pixel-by-pixel via numpy so we can *preserve*
            # coloured ink (signatures, blue dates, red stamps) that lies
            # under a whiteout rectangle. Black/grey printed text gets
            # covered as before; coloured ink survives.
            try:
                color_mask = _build_color_mask(img)
            except Exception as e:
                log.debug("Could not build color mask for rebuild: %s", e)
                color_mask = None

            arr = np.asarray(img, dtype=np.uint8).copy()
            ih, iw = arr.shape[0], arr.shape[1]
            for item in items:
                x0, y0, x1, y1 = item["bbox"]
                fs = item["fontsize"]
                pad_w = max(1.5, fs * _WHITEOUT_PAD_X)
                pad_h = max(1.5, fs * _WHITEOUT_PAD_Y)
                rx0 = max(0, int((x0 - pad_w) * _RENDER_SCALE))
                ry0 = max(0, int((y0 - pad_h) * _RENDER_SCALE))
                rx1 = min(iw, int((x1 + pad_w) * _RENDER_SCALE))
                ry1 = min(ih, int((y1 + pad_h) * _RENDER_SCALE))
                if rx1 <= rx0 or ry1 <= ry0:
                    continue
                if color_mask is not None:
                    region = arr[ry0:ry1, rx0:rx1]
                    sub_mask = color_mask[ry0:ry1, rx0:rx1]
                    # Whiteout only pixels that are NOT coloured ink.
                    region[~sub_mask] = [255, 255, 255]
                else:
                    arr[ry0:ry1, rx0:rx1] = 255

            img = Image.fromarray(arr, mode="RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88, optimize=True)
            bg_bytes = buf.getvalue()

            new_page = out.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(rect, stream=bg_bytes, keep_proportion=False)

            # Pre-compute neighbour-aware right/bottom limits for every
            # item on this page so translated cell text can't bleed into
            # the next cell or row.
            bounds = _compute_neighbor_bounds(
                items, rect.width, rect.height,
            )

            # ---- Translation overlays --------------------------------------
            for idx, item in enumerate(items):
                tr = item["text"]
                if not tr:
                    continue
                x0, y0, x1, y1 = item["bbox"]
                fs = item["fontsize"]
                align_name = item["align"]
                is_heading = item["is_heading"]
                right_limit, bottom_limit = bounds[idx]

                # For center / right aligned blocks (typical for headings,
                # signatures, addresses), keep the box centered on the
                # original midpoint and grow symmetrically - but never past
                # the neighbour-imposed right limit.
                if align_name == "center":
                    midx = (x0 + x1) / 2.0
                    max_half = min(midx - 6.0, right_limit - midx)
                    half_w = max((x1 - x0) / 2.0, min(rect.width * 0.32, max_half))
                    bx0 = max(6.0, midx - half_w)
                    bx1 = min(right_limit, midx + half_w)
                elif align_name == "right":
                    bx1 = min(right_limit, x1 + max(8.0, fs * 0.5))
                    width_needed = max(x1 - x0, rect.width * 0.35)
                    bx0 = max(6.0, bx1 - width_needed)
                else:  # left / default
                    bx0 = max(6.0, x0)
                    right_room = max(0.0, right_limit - x1)
                    grow_right = min(right_room, max(x1 - x0, rect.width * 0.35))
                    bx1 = x1 + grow_right

                # Vertical growth: capped by the nearest neighbour below.
                bottom_room = max(0.0, bottom_limit - y1)
                # Headings get a small downward budget; body text more
                # generous because translations are often longer than the
                # source line.
                grow_down = min(bottom_room, fs * (3.0 if is_heading else 6.0))
                box = fitz.Rect(bx0, y0, bx1, y1 + grow_down)

                fitz_align = _fitz_align(align_name)

                cur_fs = max(_MIN_FONT_SIZE, fs)
                wrote = False
                # Try shrinking the font progressively until the text fits.
                while cur_fs >= _MIN_FONT_SIZE:
                    tw = fitz.TextWriter(new_page.rect)
                    overflow = tw.fill_textbox(
                        box,
                        tr,
                        font=primary,
                        fontsize=cur_fs,
                        lineheight=1.18 if is_heading else 1.22,
                        align=fitz_align,
                    )
                    if not overflow:
                        tw.write_text(new_page)
                        wrote = True
                        break
                    cur_fs -= 0.5

                if not wrote:
                    tw = fitz.TextWriter(new_page.rect)
                    tw.fill_textbox(
                        box,
                        tr,
                        font=primary,
                        fontsize=_MIN_FONT_SIZE,
                        lineheight=1.15,
                        align=fitz_align,
                    )
                    tw.write_text(new_page)

        from .inplace import save_compact

        progress.finish("rebuild")
        progress.start("save")
        return save_compact(out)
    finally:
        src_doc.close()
        out.close()
