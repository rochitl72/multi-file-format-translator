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
        from . import inplace, ocr_overlay

        # Step 2: Explicit force (API/CLI only; the UI no longer offers it).
        if force_ocr:
            log.info("PDF: force_ocr set; using layout-preserving OCR overlay path.")
            return ocr_overlay.extract(
                path, ocr=True, force_ocr=True, ocr_lang=ocr_lang, **opts
            )

        # Step 3: Profile the pages and route automatically. ``ocr=False`` is
        # honoured as "never OCR" for callers that pass it explicitly.
        from .profile import profile_pdf

        prof = profile_pdf(path, src_lang)
        log.info("PDF profile: %s", prof.summary())
        if prof.use_ocr and ocr:
            log.info("PDF: OCR overlay chosen automatically (%s).", prof.reason)
            segs, ctx = ocr_overlay.extract(
                path, ocr=True, force_ocr=True, ocr_lang=ocr_lang, **opts
            )
        else:
            segs, ctx = inplace.extract(path, **opts)
        if isinstance(ctx, dict):
            ctx["profile"] = prof.summary()
        return segs, ctx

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
