"""In-process Tesseract OCR backend — no subprocess, no CLI shim.

``pytesseract`` (the library ``ocr_overlay.py`` used to call directly) only
knows how to *shell out* to a ``tesseract`` command-line binary and parse the
TSV file it writes. On a locked-down server with no system ``tesseract``
package available, that forced a hand-written shim script translating the
CLI's calling convention into :mod:`tesserocr` calls — a script that lived
outside the repo, was not version controlled, and had exactly one bug
(treating ``"tsv" in args`` as the TSV-output trigger, when pytesseract
actually requests it via ``-c tessedit_create_tsv=1``) that silently
collapsed every OCR page into "zero words recognised" for weeks.

This module removes the subprocess/shim/TSV-file hop entirely: it drives
:mod:`tesserocr` (a self-contained Tesseract + Leptonica engine with a normal
Python API) directly, in-process, and returns the exact same dict shape
``pytesseract.image_to_data(..., output_type=Output.DICT)`` returns — so
``ocr_overlay.py`` does not need to know which backend produced it.

If ``tesserocr`` is not installed (e.g. a developer machine with a real
system ``tesseract`` already on PATH), this falls back to ``pytesseract``
talking to that real binary. It never falls back to a hand-rolled shim.
"""
from __future__ import annotations

import logging
from typing import Any

from ..paths import VENDORED_TESSDATA_DIR

log = logging.getLogger(__name__)

_TESSDATA_KEYS = (
    "level",
    "page_num",
    "block_num",
    "par_num",
    "line_num",
    "word_num",
    "left",
    "top",
    "width",
    "height",
    "conf",
    "text",
)


def _empty_result() -> dict[str, list[Any]]:
    return {k: [] for k in _TESSDATA_KEYS}


def _tessdata_dir() -> str:
    import os

    return os.environ.get("TESSDATA_PREFIX", str(VENDORED_TESSDATA_DIR))


def _image_to_data_tesserocr(img: Any, lang: str) -> dict[str, list[Any]]:
    """Build a pytesseract-shaped TSV dict by walking tesserocr's word iterator.

    Tesseract's own TSV writer increments block/par/line counters whenever
    the result iterator crosses into a new block/paragraph/line; we do the
    same with :meth:`PyResultIterator.IsAtBeginningOf`, so the grouping
    ``ocr_overlay.py`` relies on (``data["block_num"]``/``par_num``/``line_num``)
    is the real Tesseract layout analysis, not a flattened approximation.
    """
    import tesserocr

    out = _empty_result()
    page_num = 1
    word_num_in_line = 0
    block = par = line = -1
    prev_line_key: tuple[int, int, int] | None = None

    with tesserocr.PyTessBaseAPI(path=_tessdata_dir(), lang=lang) as api:
        api.SetImage(img)
        api.Recognize()
        it = api.GetIterator()
        if it is None:
            return out
        while True:
            if it.IsAtBeginningOf(tesserocr.RIL.BLOCK):
                block += 1
            if it.IsAtBeginningOf(tesserocr.RIL.PARA):
                par += 1
            if it.IsAtBeginningOf(tesserocr.RIL.TEXTLINE):
                line += 1

            text = (it.GetUTF8Text(tesserocr.RIL.WORD) or "").strip()
            if text:
                line_key = (block, par, line)
                if line_key != prev_line_key:
                    word_num_in_line = 0
                    prev_line_key = line_key
                word_num_in_line += 1

                conf = it.Confidence(tesserocr.RIL.WORD)
                x0, y0, x1, y1 = it.BoundingBox(tesserocr.RIL.WORD)

                out["level"].append(5)  # 5 == word, matching Tesseract's TSV levels
                out["page_num"].append(page_num)
                out["block_num"].append(block)
                out["par_num"].append(par)
                out["line_num"].append(line)
                out["word_num"].append(word_num_in_line)
                out["left"].append(x0)
                out["top"].append(y0)
                out["width"].append(x1 - x0)
                out["height"].append(y1 - y0)
                out["conf"].append(conf)
                out["text"].append(text)

            if not it.Next(tesserocr.RIL.WORD):
                break
    return out


def _image_to_data_pytesseract(img: Any, lang: str) -> dict[str, list[Any]]:
    import pytesseract

    data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    return {k: list(data.get(k, [])) for k in _TESSDATA_KEYS}


def image_to_data(img: Any, lang: str = "eng") -> dict[str, list[Any]]:
    """Word-level OCR with full block/paragraph/line hierarchy.

    Tries the bundled :mod:`tesserocr` engine first (no subprocess, works
    with the vendored tessdata, no PATH/shim dependency); falls back to a
    real system ``tesseract`` binary via :mod:`pytesseract` if tesserocr is
    not installed. Raises if neither is available — callers should catch
    and degrade (``ocr_overlay.py`` already treats OCR failure as "zero
    words on this page" rather than failing the whole job).
    """
    try:
        import tesserocr  # noqa: F401
    except ImportError:
        pass
    else:
        return _image_to_data_tesserocr(img, lang)

    try:
        import pytesseract  # noqa: F401
    except ImportError as e:
        raise RuntimeError(
            "No OCR backend available: neither 'tesserocr' nor 'pytesseract' "
            "is installed. Run: pip install tesserocr"
        ) from e

    log.warning(
        "tesserocr not installed; falling back to pytesseract + system "
        "tesseract binary. Install tesserocr for a self-contained, "
        "subprocess-free OCR path: pip install tesserocr",
    )
    return _image_to_data_pytesseract(img, lang)
