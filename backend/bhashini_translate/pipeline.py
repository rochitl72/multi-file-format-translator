"""Pipeline glue: take a path + target lang(s), produce output files.

This module is the **orchestration layer** between “a path on disk” and the NMT
model. It does not know PDF vs HTML internals — only the **format driver**
contract (:class:`~bhashini_translate.format_registry.BaseHandler`):

    segments, ctx = driver.extract(path, **kwargs)
    translated = translator.translate(segments, src, tgt)
    body = driver.rebuild(translated, ctx_with_target_lang)

---------------------------------------------------------------------------
Single-file flow (``translate_file``) — step by step
---------------------------------------------------------------------------
1. ``get_handler(input_path)`` — extension → registered :class:`~bhashini_translate.format_registry.BaseHandler` subclass.
2. ``_extract_kwargs`` — optional CSV columns, JSON keys, PDF body font / OCR flags.
3. ``extract`` on that object — build ordered ``segments`` + opaque ``context``.
4. If ``extract_only``, return segments for inspection (no model).
5. ``translator.translate`` — same-length list of strings in target language.
6. Second ``extract`` — fresh context for rebuild (PDF mutates context).
7. Inject ``target_lang`` and ``pdf_opts`` when ``needs_target_lang`` is true.
8. ``rebuild`` — string or bytes; pipeline writes to disk.

---------------------------------------------------------------------------
Directory flow (``translate_directory``)
---------------------------------------------------------------------------
1. Walk the tree, skip ``DEFAULT_SKIP_DIRS`` (``node_modules``, ``.git``, …).
2. Split files into supported vs unsupported.
3. Call ``translate_file`` per supported file (translator cache dedupes strings).
4. Optionally ``copy2`` unsupported files into each language output tree.

Output layout
---------------
Single file::

    out_dir/<lang>/<original_filename>

Directory::

    out_dir/<lang>/<relative_path>/<filename>
"""

from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import Iterable

from .file_formats import get_handler
from .format_registry import _REGISTRY  # type: ignore  (used to check ext support)
from .languages import normalize_lang
from . import langcheck, progress
from .translator import Translator

log = logging.getLogger(__name__)


def _safe_tess(iso: str) -> str | None:
    try:
        from .languages import tesseract_lang_from_iso

        return tesseract_lang_from_iso(iso)
    except Exception:
        return None


def _extract_kwargs(
    handler_name: str,
    *,
    columns: list[str] | None = None,
    json_keys: list[str] | None = None,
    pdf_opts: dict | None = None,
    ocr: bool = False,
    ocr_lang: str | None = None,
    force_ocr: bool = False,
    src_lang: str | None = None,
) -> dict:
    """Build optional keyword args for ``handler.extract`` (per-format options)."""
    extract_kwargs: dict = {}
    if columns and handler_name == "csv":
        extract_kwargs["columns"] = columns
    if json_keys and handler_name == "json":
        extract_kwargs["json_keys"] = json_keys
    if handler_name == "pdf":
        po = pdf_opts or {}
        extract_kwargs["body_font_size"] = float(po.get("font_size", 11.0))
        if ocr or force_ocr:
            extract_kwargs["ocr"] = True
            # Default OCR language to the source language so we don't silently
            # OCR Indic PDFs in English (which produces garbage). The caller
            # may still pass an explicit `ocr_lang` (e.g. all-22 mode).
            effective_ocr_lang = ocr_lang
            if not effective_ocr_lang and src_lang:
                try:
                    from .languages import tesseract_lang_from_iso

                    effective_ocr_lang = tesseract_lang_from_iso(src_lang)
                except Exception:
                    effective_ocr_lang = None
            if effective_ocr_lang:
                extract_kwargs["ocr_lang"] = effective_ocr_lang
        if force_ocr:
            extract_kwargs["force_ocr"] = True
        if src_lang:
            extract_kwargs["src_lang"] = src_lang
    return extract_kwargs


# Directories we skip when walking a project tree. Conservative defaults that
# cover Node, Python, Git, build outputs, and editor caches.
DEFAULT_SKIP_DIRS = {
    "node_modules", ".git", ".next", ".nuxt", "dist", "build", "out",
    ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".cache", ".idea", ".vscode", "coverage", ".turbo", ".parcel-cache",
}


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in _REGISTRY


# ---------------------------------------------------------------------------
# Single file
# ---------------------------------------------------------------------------
def translate_file(
    input_path: str,
    out_dir: str,
    src: str,
    targets: Iterable[str],
    translator: Translator | None = None,
    columns: list[str] | None = None,
    extract_only: bool = False,
    rel_dir: str = "",     # used by directory mode; sub-path under <lang>/
    pdf_opts: dict | None = None,
    ocr: bool = False,
    ocr_lang: str | None = None,
    force_ocr: bool = False,
    json_keys: list[str] | None = None,
) -> dict[str, str]:
    """Translate `input_path` into each `targets` language. Returns {tgt: path}."""
    handler = get_handler(input_path)
    extract_kwargs = _extract_kwargs(
        handler.name,
        columns=columns,
        json_keys=json_keys,
        pdf_opts=pdf_opts,
        ocr=ocr,
        ocr_lang=ocr_lang,
        force_ocr=force_ocr,
        src_lang=src,
    )

    log.info("Extracting segments from %s ...", input_path)
    progress.report("extract", 0, 1)
    t0 = time.perf_counter()
    segments, ctx = handler.extract(input_path, **extract_kwargs)
    progress.report("extract", 1, 1)
    log.info("  %d segments extracted in %.2fs", len(segments), time.perf_counter() - t0)

    if extract_only:
        return {"__extracted__": segments}

    if translator is None:
        translator = Translator()

    src = normalize_lang(src)

    # Wrong source language? Compare the text's script with the selected language.
    verdict = langcheck.check_source(segments, src)
    if verdict.action == "switch":
        log.warning("Source language corrected %s -> %s: %s", src, verdict.src, verdict.notice)
        progress.notice(verdict.notice or "")
        src = verdict.src
        ocr_lang_new = ocr_lang
        if ocr_lang_new is None or ocr_lang_new == _safe_tess(normalize_lang(extract_kwargs.get("src_lang") or "en")):
            ocr_lang_new = None  # let _extract_kwargs derive it from the corrected language
        extract_kwargs = _extract_kwargs(
            handler.name,
            columns=columns,
            json_keys=json_keys,
            pdf_opts=pdf_opts,
            ocr=ocr,
            ocr_lang=ocr_lang_new,
            force_ocr=force_ocr,
            src_lang=src,
        )
        # The page profile can change with the right language (legacy-font -> OCR),
        # so extract again before translating.
        segments, ctx = handler.extract(input_path, **extract_kwargs)

    written: dict[str, str] = {}
    for tgt_raw in targets:
        tgt = normalize_lang(tgt_raw)
        log.info("Translating %s -> %s ...", src, tgt)
        t1 = time.perf_counter()
        translated = translator.translate(segments, src=src, tgt=tgt)
        log.info("  %d segments in %.2fs", len(translated), time.perf_counter() - t1)

        # PDF rebuild mutates `ctx`; always take a fresh extract for this language.
        _, ctx_for_lang = handler.extract(input_path, **extract_kwargs)

        # Handlers with `needs_target_lang` (PDF) choose fonts / RTL using this.
        if handler.needs_target_lang and isinstance(ctx_for_lang, dict):
            ctx_for_lang["target_lang"] = tgt
            if pdf_opts:
                ctx_for_lang.update(pdf_opts)

        progress.report("rebuild", 0, 1)
        body = handler.rebuild(translated, ctx_for_lang)
        progress.report("rebuild", 1, 1)

        out_path = Path(out_dir) / tgt / rel_dir / Path(input_path).name
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if handler.binary:
            with open(out_path, "wb") as f:
                f.write(body)
        else:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(body)
        written[tgt] = str(out_path)
        log.info("  wrote %s", out_path)
    return written


# ---------------------------------------------------------------------------
# Directory (project mirror)
# ---------------------------------------------------------------------------
def translate_directory(
    input_dir: str,
    out_dir: str,
    src: str,
    targets: Iterable[str],
    translator: Translator | None = None,
    columns: list[str] | None = None,
    extract_only: bool = False,
    skip_dirs: set[str] | None = None,
    pdf_opts: dict | None = None,
    ocr: bool = False,
    ocr_lang: str | None = None,
    force_ocr: bool = False,
    copy_unsupported: bool = True,
    json_keys: list[str] | None = None,
) -> dict[str, list[str]]:
    """Walk `input_dir` and translate every supported file.

    Unsupported files (images, CSS, binaries, etc.) are *copied*
    verbatim into each output tree by default, so the result is a working
    project mirror. Set copy_unsupported=False to skip them.
    """
    skip = (skip_dirs or set()) | DEFAULT_SKIP_DIRS
    base = Path(input_dir).resolve()
    if not base.is_dir():
        raise ValueError(f"Not a directory: {input_dir}")

    # Pre-collect file lists once so logs are useful.
    translatable: list[Path] = []
    others: list[Path] = []
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        if any(part in skip for part in p.relative_to(base).parts):
            continue
        (translatable if is_supported(p) else others).append(p)

    log.info("Project scan: %d translatable files, %d other files (skipping %s)",
             len(translatable), len(others), sorted(skip))

    if extract_only:
        # Aggregate extracted segments across files for inspection.
        all_segs: dict[str, list[str]] = {}
        for f in translatable:
            try:
                handler = get_handler(str(f))
                ek = _extract_kwargs(
                    handler.name,
                    columns=columns,
                    json_keys=json_keys,
                    pdf_opts=pdf_opts,
                    ocr=ocr,
                    ocr_lang=ocr_lang,
                    force_ocr=force_ocr,
                    src_lang=src,
                )
                segs, _ = handler.extract(str(f), **ek)
                all_segs[str(f.relative_to(base))] = segs
            except Exception as e:
                log.warning("extract-only failed on %s: %s", f, e)
        return {"__extracted__": all_segs}  # type: ignore

    if translator is None:
        translator = Translator()

    written_per_lang: dict[str, list[str]] = {normalize_lang(t): [] for t in targets}

    # 1) Translate every supported file (the Translator's LRU cache deduplicates
    #    across files automatically — "Submit" appearing in 12 components hits
    #    the model exactly once).
    for f in translatable:
        rel = f.relative_to(base).parent  # parent dir under base
        try:
            results = translate_file(
                input_path=str(f),
                out_dir=out_dir,
                src=src,
                targets=targets,
                translator=translator,
                columns=columns,
                rel_dir=str(rel) if str(rel) != "." else "",
                pdf_opts=pdf_opts,
                ocr=ocr,
                ocr_lang=ocr_lang,
                force_ocr=force_ocr,
                json_keys=json_keys,
            )
            for lang, path in results.items():
                written_per_lang[lang].append(path)
        except Exception as e:
            log.warning("Skipping %s: %s", f, e)

    # 2) Copy unsupported files verbatim into every output tree.
    if copy_unsupported:
        for f in others:
            rel = f.relative_to(base)
            for lang in written_per_lang:
                dest = Path(out_dir) / lang / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)

    return written_per_lang
