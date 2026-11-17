"""Start-up self-check: fail loud and specific instead of failing silently on job 1.

Three things this app depends on for every job, checked once at process
start-up so a misconfigured deployment is caught in the logs (and in
``/api/health``) before a user ever submits a document, instead of surfacing
as a vague per-job error:

1. **Fonts resolve** for every scheduled language (no network fetch — see
   :mod:`bhashini_translate.fonts` — so this should always succeed if the repo's
   vendored assets are present; a failure here means the deployment is
   missing ``bhashini_translate/assets/fonts/`` or has corrupted it).
2. **OCR recognises a known sample image** (catches a missing/misconfigured
   OCR engine or tessdata directory before it surfaces as "cannot save with
   zero pages" on a real document).
3. **The translation model answers a test string** (catches missing model
   weights or a bad ``BHASHINI_DEVICE``/CUDA setup).

This module does not raise: it always returns a result dict so the caller
(``app.py``'s startup event) can decide whether to log-and-continue or treat
it as fatal, and so ``/api/health`` can report the same structured result.
"""
from __future__ import annotations

import logging
import time
from typing import Any

log = logging.getLogger(__name__)


def _check_fonts() -> dict[str, Any]:
    from .fonts import font_for_iso
    from .languages import ENGLISH, SCHEDULED_LANGUAGES

    # SCHEDULED_LANGUAGES entries are (iso, name, flores) tuples; English is
    # tracked separately as the one fixed source language (see languages.py
    # / app.py's /api/languages route).
    isos = [ENGLISH[0]] + [entry[0] for entry in SCHEDULED_LANGUAGES]

    failures: dict[str, str] = {}
    checked = 0
    for iso in isos:
        checked += 1
        try:
            p = font_for_iso(iso)
            if not p.is_file() or p.stat().st_size == 0:
                failures[iso] = f"resolved to {p} but it is missing/empty"
        except Exception as e:
            failures[iso] = str(e)
    return {
        "ok": not failures,
        "checked": checked,
        "failures": failures,
    }


def _check_ocr() -> dict[str, Any]:
    try:
        from PIL import Image, ImageDraw

        from .pdf import _tesseract_backend

        img = Image.new("RGB", (400, 80), "white")
        d = ImageDraw.Draw(img)
        d.text((10, 10), "Hello Bhashini Self Check", fill="black")
        data = _tesseract_backend.image_to_data(img, lang="eng")
        words = [w for w in data.get("text", []) if w.strip()]
        if not words:
            return {
                "ok": False,
                "error": "OCR engine ran but recognised zero words on a "
                "known sample image — check the tessdata directory "
                "(TESSDATA_PREFIX) and the OCR backend install.",
            }
        return {"ok": True, "sample_words_recognized": len(words)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _check_translator(translator) -> dict[str, Any]:
    try:
        from .languages import SCHEDULED_LANGUAGES

        tgt = SCHEDULED_LANGUAGES[0][0] if SCHEDULED_LANGUAGES else None
        if tgt is None:
            return {"ok": False, "error": "no scheduled language to test with"}
        out = translator.translate(["Hello, this is a self-check."], "en", tgt)
        ok = bool(out) and bool(out[0].strip())
        return {
            "ok": ok,
            "src": "en",
            "tgt": tgt,
            "sample_output": out[0] if out else None,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def run_self_check(translator) -> dict[str, Any]:
    """Run all three checks and return a combined, structured result.

    ``translator`` must already be loaded (``_ensure_loaded()`` called) —
    this function does not load it, so the caller controls when that
    (potentially slow) step happens relative to this check.
    """
    t0 = time.perf_counter()
    result: dict[str, Any] = {
        "fonts": _check_fonts(),
        "ocr": _check_ocr(),
        "translator": _check_translator(translator),
    }
    result["ok"] = all(result[k]["ok"] for k in ("fonts", "ocr", "translator"))
    result["checked_at"] = time.time()
    result["duration_ms"] = int((time.perf_counter() - t0) * 1000)

    if result["ok"]:
        log.info("Self-check passed (%d ms).", result["duration_ms"])
    else:
        for name in ("fonts", "ocr", "translator"):
            sub = result[name]
            if not sub["ok"]:
                log.error("Self-check FAILED: %s -> %s", name, sub)
    return result
