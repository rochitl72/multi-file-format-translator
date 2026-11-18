"""PDF handler: wires :class:`~bhashini_translate.format_registry.BaseHandler` to MuPDF code.

Process flow (high level)
-------------------------
1. **Registration** — ``bhashini_translate.file_formats.pdf`` imports
   this class and calls ``register(PdfHandler())`` on :mod:`bhashini_translate.format_registry`.

2. **Extract** — See :meth:`PdfHandler.extract`:
   - :mod:`profile` measures each page and picks the route automatically:
     **born-digital** → :mod:`inplace` (bbox, font metadata, alignment hints),
     or scanned / legacy-font → :mod:`ocr_overlay` (layout-preserving OCR).
     The UI has no OCR toggles any more; ``force_ocr`` remains for API/CLI use.

3. **Translate** — :mod:`bhashini_translate.pipeline` sends ``segments`` to the
   NMT model; order must match 1:1 on rebuild.

4. **Rebuild** — See :meth:`PdfHandler.rebuild`:
   - ``mode == "reflow"`` → :func:`reflow.rebuild`.
   - Else → :func:`inplace.rebuild`: redact old text in each bbox, draw
     translated lines with fitted fonts (Indic uses ``insert_htmlbox``).

5. **Context** — Pipeline injects ``target_lang`` and PDF options (e.g.
   ``pdf_fit``) into ``ctx`` before rebuild so fonts and fitting behave per
   language.
"""

from __future__ import annotations

import logging

from bhashini_translate.format_registry import BaseHandler

log = logging.getLogger(__name__)


class PdfHandler(BaseHandler):
    extensions = (".pdf",)
    name = "pdf"
    binary = True
    needs_target_lang = True

    def extract(
        self,
        path: str,
        ocr: bool = False,
        ocr_lang: str = "eng",
        force_ocr: bool = False,
        src_lang: str | None = None,
        **opts,
    ):
        # Step 1: Import lazily so CLI/API startup does not load fitz unless PDF is used.
        from bhashini_translate import progress

        from . import inplace, ocr_overlay

        def _ocr(**kw):
            progress.start("ocr")
            out = ocr_overlay.extract(path, ocr=True, force_ocr=True, ocr_lang=ocr_lang, **kw)
            progress.finish("ocr")
            progress.start("extract")
            return out

        # Step 2: Explicit force (API/CLI only; the UI no longer offers it).
        if force_ocr:
            log.info("PDF: force_ocr set; using layout-preserving OCR overlay path.")
            return _ocr(**opts)

        # Step 3: Profile the pages and route automatically. ``ocr=False`` is
        # honoured as "never OCR" for callers that pass it explicitly.
        from .profile import profile_pdf

        prof = profile_pdf(path, src_lang)
        log.info("PDF profile: %s", prof.summary())
        if prof.use_ocr and prof.corrupt_ratio and ocr and not self._ocr_pack_installed(src_lang, ocr_lang):
            # Damaged text layer but no OCR language pack to fall back on: keep the
            # digital text rather than failing the job, and say so.
            progress.notice(
                f"About {prof.corrupt_ratio:.0%} of the words in this PDF's text layer are damaged "
                "(broken font), so some words may be mistranslated."
            )
            prof = type(prof)("digital", "damaged text layer, no OCR pack installed", prof.pages, prof.corrupt_ratio)
        if prof.use_ocr and ocr:
            log.info("PDF: OCR overlay chosen automatically (%s).", prof.reason)
            segs, ctx = _ocr(**opts)
        else:
            progress.skip("ocr", "PDF has real text" if not prof.use_ocr else "OCR not available for this language")
            progress.start("extract")
            segs, ctx = inplace.extract(path, **opts)
        if isinstance(ctx, dict):
            ctx["profile"] = prof.summary()
        return segs, ctx

    @staticmethod
    def _ocr_pack_installed(src_lang: str | None, ocr_lang: str | None) -> bool:
        from bhashini_translate.languages import _tesseract_installed_langs, tesseract_lang_from_iso

        installed = _tesseract_installed_langs()
        if not installed:
            return True  # cannot tell; let OCR try
        try:
            want = (ocr_lang or tesseract_lang_from_iso(src_lang or "en")).split("+")
        except Exception:
            return False
        return all(code in installed for code in want)

    def rebuild(self, translated, context):
        mode = context.get("mode")

        # Step 1: Layout-preserving OCR overlay (signatures/stamps preserved).
        if mode == "ocr_overlay":
            from . import ocr_overlay

            return ocr_overlay.rebuild(translated, context)

        # Step 2: Legacy reflow mode (paragraphs on blank A4).
        if mode == "reflow":
            from . import reflow

            return reflow.rebuild(translated, context)

        # Step 3: Default — same geometry as source, redact + rewrite per line.
        from . import inplace

        return inplace.rebuild(translated, context)
