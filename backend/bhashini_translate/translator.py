"""IIITH onemtbig — CTranslate2 + SentencePiece (bundled under `bhashini_iiith-2/`).

Loads weights from `paths.IIITH_ONEMTBIG_VERSION_DIR` unless overridden with
`BHASHINI_IIITH_ONEMT_DIR`. Multilingual pairs are selected via the same
language-family prefix strings as the upstream Triton `model.py`.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Sequence

from .iiith_onemtbig import (
    assert_onemt_supports,
    get_model_inputs,
    onemt_lang_key,
    split_into_sentence_chunks,
)
from . import progress
from .languages import normalize_lang

log = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(
    r"(?:(?<!\w)(?:\+?\d{1,3}[\s\-\.]?)?(?:\(?\d{2,5}\)?[\s\-\.]?)?)"
    r"(?:\d[\s\-\.]?){7,}\d(?!\w)"
)
_AADHAAR_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE)
_SENSITIVE_RE = re.compile(
    f"(?:{_EMAIL_RE.pattern})|(?:{_PHONE_RE.pattern})|(?:{_AADHAAR_RE.pattern})|(?:{_PAN_RE.pattern})",
    re.IGNORECASE,
)


def _pii_preserving_segments(text: str) -> tuple[list[str], list[tuple[bool, str]]]:
    parts: list[str] = []
    plan: list[tuple[bool, str]] = []
    last = 0
    for m in _SENSITIVE_RE.finditer(text):
        if m.start() > last:
            chunk = text[last : m.start()]
            plan.append((True, chunk))
            if chunk.strip():
                parts.append(chunk.strip())
        plan.append((False, m.group(0)))
        last = m.end()
    tail = text[last:]
    if tail:
        plan.append((True, tail))
        if tail.strip():
            parts.append(tail.strip())
    return parts, plan


def _pii_rebuild(plan: list[tuple[bool, str]], translated_parts: list[str]) -> str:
    out: list[str] = []
    it = iter(translated_parts)
    for is_tr, chunk in plan:
        if not is_tr:
            out.append(chunk)
            continue
        if not chunk.strip():
            out.append(chunk)
            continue
        tr = next(it)
        lead = chunk[: len(chunk) - len(chunk.lstrip())]
        trail = chunk[len(chunk.rstrip()) :]
        out.append(f"{lead}{tr}{trail}")
    return "".join(out)


class Translator:
    """Stateful translator: one CT2 model, reuse across files."""

    MODEL_ID = "onemtbig"

    def __init__(
        self,
        device: str | None = None,
        model_dir: str | Path | None = None,
        batch_size: int = 16,  # unused (CT2 uses full iterable); kept for CLI compatibility
        cache_size: int = 50_000,
        beam_size: int | None = None,
    ):
        _ = cache_size  # reserved for future LRU; segment cache uses _kv dict
        self._model_root = Path(model_dir) if model_dir else self._default_model_dir()
        self.device = device or os.environ.get("BHASHINI_DEVICE", "cpu")
        self.batch_size = batch_size
        self.beam_size = int(beam_size or os.environ.get("BHASHINI_BEAM_SIZE", "5"))
        self._ct2 = None
        self._sp = None

    def _default_model_dir(self) -> Path:
        from .iiith_onemtbig import default_model_version_dir

        return default_model_version_dir()

    def _ensure_loaded(self) -> None:
        if self._ct2 is not None:
            return
        import ctranslate2
        import sentencepiece as spm

        root = self._model_root
        sp_path = root / "onemtbig_spm.model"
        ct2_dir = root / "ct2_model"
        if not sp_path.is_file():
            raise FileNotFoundError(
                f"IIITH SentencePiece model missing: {sp_path}\n"
                "Set BHASHINI_IIITH_ONEMT_DIR to the Triton version folder "
                "(…/model_onemtbig/1/) or unpack iiith-onemtbig under bhashini_iiith-2/."
            )
        if not (ct2_dir / "model.bin").is_file():
            raise FileNotFoundError(
                f"IIITH CTranslate2 model missing: {ct2_dir / 'model.bin'}\n"
                "Set BHASHINI_IIITH_ONEMT_DIR or install weights per bhashini_iiith-2/onemtbig/README.md."
            )
        log.info("Loading IIITH onemtbig from %s (device=%s) …", root, self.device)
        self._sp = spm.SentencePieceProcessor(model_file=str(sp_path))
        self._ct2 = ctranslate2.Translator(str(ct2_dir), device=self.device)

    def translate(
        self,
        texts: Sequence[str],
        src: str,
        tgt: str,
        preserve_pii: bool = True,
    ) -> list[str]:
        if not texts:
            return []
        src_iso = normalize_lang(src)
        tgt_iso = normalize_lang(tgt)
        assert_onemt_supports(src_iso)
        assert_onemt_supports(tgt_iso)
        if src_iso == tgt_iso:
            return list(texts)

        if preserve_pii:
            all_parts: list[str] = []
            plans: list[list[tuple[bool, str]]] = []
            counts: list[int] = []
            for t in texts:
                if not t or not t.strip():
                    plans.append([(True, t)])
                    counts.append(0)
                    continue
                parts, plan = _pii_preserving_segments(t)
                plans.append(plan)
                counts.append(len(parts))
                all_parts.extend(parts)

            if not all_parts:
                return list(texts)

            translated_parts = self.translate(all_parts, src=src_iso, tgt=tgt_iso, preserve_pii=False)
            rebuilt: list[str] = []
            idx = 0
            for plan, c in zip(plans, counts):
                rebuilt.append(_pii_rebuild(plan, translated_parts[idx : idx + c]))
                idx += c
            return rebuilt

        out: list[str | None] = [None] * len(texts)
        to_run: list[tuple[int, str]] = []
        for i, t in enumerate(texts):
            if not t or not t.strip():
                out[i] = t
                continue
            cached = self._cache_lookup(src_iso, tgt_iso, t)
            if cached is not None:
                out[i] = cached
            else:
                to_run.append((i, t))

        if to_run:
            translated = self._translate_many([t for _, t in to_run], src_iso, tgt_iso)
            for (i, src_text), tr in zip(to_run, translated):
                out[i] = tr
                self._cache_store(src_iso, tgt_iso, src_text, tr)
        return [o if o is not None else "" for o in out]

    def _cache_lookup(self, src: str, tgt: str, text: str) -> str | None:
        key = (src, tgt, text)
        return getattr(self, "_kv", {}).get(key)

    def _cache_store(self, src: str, tgt: str, text: str, tr: str) -> None:
        if not hasattr(self, "_kv"):
            self._kv = {}
        self._kv[(src, tgt, text)] = tr

    def _translate_many(self, texts: list[str], src_iso: str, tgt_iso: str) -> list[str]:
        self._ensure_loaded()
        sl = onemt_lang_key(src_iso)
        tl = onemt_lang_key(tgt_iso)
        assert self._sp is not None and self._ct2 is not None

        all_model_inputs: list[list[str]] = []
        source_chunk_counts: list[int] = []

        for text in texts:
            chunks = split_into_sentence_chunks(text)
            chunk_inputs: list[list[str]] = []
            for chunk in chunks:
                chunk_inputs.extend(get_model_inputs(chunk, sl, tl, self._sp))
            all_model_inputs.extend(chunk_inputs)
            source_chunk_counts.append(len(chunk_inputs))

        if not all_model_inputs:
            return ["" if (not t or not t.strip()) else t for t in texts]

        # translate_iterable is lazy, so counting results as they arrive gives
        # genuine progress (one tick per model input), not a time-based guess.
        total = len(all_model_inputs)
        progress.report("translate", 0, total)
        raw_translations = []
        for i, r in enumerate(
            self._ct2.translate_iterable(
                all_model_inputs,
                beam_size=self.beam_size,
                replace_unknowns=True,
            ),
            start=1,
        ):
            raw_translations.append(self._sp.decode(r.hypotheses[0]))
            progress.report("translate", i, total)

        start = 0
        translations: list[str] = []
        for count in source_chunk_counts:
            end = start + count
            translations.append(" ".join(raw_translations[start:end]).strip())
            start = end
        return translations
