"""PDF handler: wires :class:`~bhashini_translate.format_registry.BaseHandler` to MuPDF code.

Process flow (high level)
-------------------------
1. **Registration** — ``bhashini_translate.file_formats.pdf`` imports
   this class and calls ``register(PdfHandler())`` on :mod:`bhashini_translate.format_registry`.

2. **Extract** — See :meth:`PdfHandler.extract`:
   - Default: **born-digital** path → :mod:`inplace` walks text lines, builds a
     ``plan`` (bbox, font metadata, alignment hints) + ``segments`` list.
   - Optional **OCR / reflow**: when ``ocr=True`` and no digital text, use
     :mod:`reflow` (Tesseract paragraphs, new pages — layout not preserved).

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

        # Step 2: No OCR requested at all → fast path.
        if not ocr and not force_ocr:
            return inplace.extract(path, **opts)

        # Step 3: Force-OCR overrides any digital text in the PDF. Useful for
        # PDFs that contain legacy non-Unicode Indic fonts (Helvetica with
        # WinAnsiEncoding rendering Odia/Devanagari glyphs), or for scanned PDFs.
        # We use the layout-preserving OCR overlay path: original page kept as
        # background image (signatures/stamps/logos preserved), translations
        # overlaid in detected text bounding boxes.
        if force_ocr:
            log.info("PDF: --force-ocr set; using layout-preserving OCR overlay path.")
            return ocr_overlay.extract(
                path, ocr=True, force_ocr=True, ocr_lang=ocr_lang, **opts
            )

        # Step 4: OCR is allowed but we prefer digital text when it is real.
        segs, ctx = inplace.extract(path, **opts)
        if segs:
            # Detect legacy/non-Unicode Indic fonts: if the source language is
            # an Indic script and none of the extracted text contains a single
            # character in that Unicode block, the digital text is almost
            # certainly a legacy font and the OCR fallback is required.
            if src_lang:
                from bhashini_translate.languages import (
                    has_script_chars,
                    iso_to_script,
                    normalize_lang,
                )

                try:
                    src_iso = normalize_lang(src_lang)
                except Exception:
                    src_iso = None

                if src_iso and src_iso != "en":
                    script = iso_to_script(src_iso)
                    if script and script != "Latn":
                        sample = "\n".join(segs[: min(50, len(segs))])
                        if not has_script_chars(sample, script, min_count=3):
                            log.warning(
                                "PDF appears to use a legacy non-Unicode %s font; "
                                "extracted text has no Unicode %s characters. "
                                "Falling back to layout-preserving OCR overlay.",
                                src_iso,
                                script,
                            )
                            return ocr_overlay.extract(
                                path,
                                ocr=True,
                                force_ocr=True,
                                ocr_lang=ocr_lang,
                                **opts,
                            )

            log.info("PDF: layout-preserving path (digital text found; OCR not needed).")
            return segs, ctx

        # Step 5: No digital text at all → OCR overlay path.
        return ocr_overlay.extract(path, ocr=True, force_ocr=True, ocr_lang=ocr_lang, **opts)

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
