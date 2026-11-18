#!/usr/bin/env python3
"""Benchmark IIITH onemtbig v1.0: BLEU, chrF3, COMET-22 on IN22 + FLORES.

Scope (default): English ↔ 22 scheduled Indic languages + Indic↔Indic subset
(10 languages, 90 directions). See ``scripts/eval_config.py``.

Example::

    pip install -r requirements-eval.txt
  export PYTHONPATH="${PWD}/backend:${PWD}"
  python scripts/eval_onemtbig.py --output var/eval/onemtbig-v1.0

Quick smoke test::

  python scripts/eval_onemtbig.py --max-samples 20 --directions en-hi --skip-comet
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

# Repo root on path for backend package
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = Path(__file__).resolve().parent
for p in (_SCRIPTS, _REPO_ROOT / "backend"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from eval_config import (  # noqa: E402
    ENGLISH,
    all_evaluation_directions,
    direction_label,
)

log = logging.getLogger("eval_onemtbig")

MODEL_ID = "onemtbig"
MODEL_VERSION = "v1.0"
MODEL_PROVIDER = "IIIT Hyderabad (LTRC)"


@dataclass
class DirectionScores:
    dataset: str
    src: str
    tgt: str
    n: int
    bleu: float
    chrf3: float
    comet22: float | None


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def _flores_column(iso: str) -> str:
    from bhashini_translate.languages import ENGLISH as EN_ROW, to_flores

    if iso == ENGLISH:
        return EN_ROW[2]
    return to_flores(iso)


def _in22_sentence_column(iso: str) -> str:
    """IN22 column name for a project ISO code (aligned with onemtbig script tags)."""
    if iso == ENGLISH:
        return "sentence_eng_Latn"
    if iso == "mni":
        # Model uses mn → mni_Beng; IN22 also provides mni_Mtei (Meitei).
        return "sentence_mni_Beng"
    return f"sentence_{_flores_column(iso)}"


def _parse_directions(spec: list[str] | None) -> list[tuple[str, str]]:
    if not spec:
        return all_evaluation_directions()
    out: list[tuple[str, str]] = []
    for item in spec:
        item = item.strip()
        if "-" not in item:
            raise ValueError(f"Invalid direction {item!r}; use src-tgt (e.g. en-hi)")
        src, tgt = item.split("-", 1)
        out.append((src, tgt))
    return out


def load_in22_pairs(
    dataset_name: str,
    src: str,
    tgt: str,
    max_samples: int | None,
) -> tuple[list[str], list[str]]:
    """Load IN22-Gen or IN22-Conv via Hugging Face (requires accepted terms + login)."""
    from datasets import load_dataset

    hf_name = "ai4bharat/IN22-Gen" if dataset_name == "IN22-Gen" else "ai4bharat/IN22-Conv"
    try:
        ds = load_dataset(hf_name, "all")
    except Exception as e:
        raise RuntimeError(
            f"Cannot load {hf_name}. Accept dataset terms on Hugging Face and run "
            f"`huggingface-cli login` (or set HF_TOKEN). Original error: {e}"
        ) from e
    split = next(iter(ds.keys()))
    table = ds[split]

    col_src = _in22_sentence_column(src)
    col_tgt = _in22_sentence_column(tgt)
    if col_src not in table.column_names or col_tgt not in table.column_names:
        raise KeyError(
            f"{hf_name} missing columns {col_src!r} or {col_tgt!r}; "
            f"have: {table.column_names[:12]}..."
        )

    sources: list[str] = []
    references: list[str] = []
    for row in table:
        s = (row.get(col_src) or "").strip()
        r = (row.get(col_tgt) or "").strip()
        if not s or not r:
            continue
        sources.append(s)
        references.append(r)
        if max_samples and len(sources) >= max_samples:
            break
    return sources, references


def _flores101_file_code(flores_tag: str) -> str:
    """FLORES-101 on-disk prefix (``hin`` from ``hin_Deva``)."""
    return flores_tag.split("_")[0]


def _ensure_flores101_tar(data_dir: Path) -> Path:
    """Download and extract FLORES-101 dev/devtest if missing."""
    import tarfile
    import urllib.request

    data_dir.mkdir(parents=True, exist_ok=True)
    tar_path = data_dir / "flores101_dataset.tar.gz"
    root = data_dir / "flores101_dataset"
    if (root / "devtest" / "eng.devtest").is_file():
        return root
    if not tar_path.is_file():
        url = "https://dl.fbaipublicfiles.com/flores101/dataset/flores101_dataset.tar.gz"
        log.info("Downloading FLORES-101 from %s …", url)
        urllib.request.urlretrieve(url, tar_path)
    log.info("Extracting %s …", tar_path)
    with tarfile.open(tar_path, "r:gz") as tf:
        tf.extractall(data_dir)
    return root


def load_flores_pairs(
    src: str,
    tgt: str,
    max_samples: int | None,
    data_dir: Path,
) -> tuple[list[str], list[str]]:
    col_src = _flores101_file_code(_flores_column(src))
    col_tgt = _flores101_file_code(_flores_column(tgt))
    root = _ensure_flores101_tar(data_dir)
    split = "devtest"
    path_src = root / split / f"{col_src}.{split}"
    path_tgt = root / split / f"{col_tgt}.{split}"
    if not path_src.is_file() or not path_tgt.is_file():
        raise KeyError(
            f"FLORES-101 missing {path_src.name} or {path_tgt.name} "
            f"(language may not be in FLORES-101; use IN22 for full 22-lang coverage)"
        )

    src_lines = path_src.read_text(encoding="utf-8").splitlines()
    tgt_lines = path_tgt.read_text(encoding="utf-8").splitlines()
    if len(src_lines) != len(tgt_lines):
        raise ValueError(
            f"FLORES line count mismatch {col_src}({len(src_lines)}) vs {col_tgt}({len(tgt_lines)})"
        )

    sources: list[str] = []
    references: list[str] = []
    for s, r in zip(src_lines, tgt_lines):
        s, r = s.strip(), r.strip()
        if not s or not r:
            continue
        sources.append(s)
        references.append(r)
        if max_samples and len(sources) >= max_samples:
            break
    return sources, references


def translate_batch(
    translator,
    sources: list[str],
    src: str,
    tgt: str,
    batch_size: int,
) -> list[str]:
    hyps: list[str] = []
    for i in range(0, len(sources), batch_size):
        chunk = sources[i : i + batch_size]
        hyps.extend(
            translator.translate(chunk, src=src, tgt=tgt, preserve_pii=False)
        )
    return hyps


def score_bleu_chrf(hypotheses: list[str], references: list[str]) -> tuple[float, float]:
    import sacrebleu

    bleu = sacrebleu.corpus_bleu(hypotheses, [references])
    chrf = sacrebleu.CHRF(word_order=3)
    chrf_score = chrf.corpus_score(hypotheses, [references])
    return float(bleu.score), float(chrf_score.score)


# COMET model is heavy; cache across calls so we only load it once per process.
_COMET_MODEL = None


def _load_comet_model():
    global _COMET_MODEL
    if _COMET_MODEL is None:
        from comet import download_model, load_from_checkpoint

        model_path = download_model("Unbabel/wmt22-comet-da")
        _COMET_MODEL = load_from_checkpoint(model_path)
    return _COMET_MODEL


def score_comet22(
    sources: list[str],
    hypotheses: list[str],
    references: list[str],
    batch_size: int,
    gpus: int,
    num_workers: int,
) -> float:
    model = _load_comet_model()
    data = [
        {"src": s, "mt": h, "ref": r}
        for s, h, r in zip(sources, hypotheses, references)
    ]
    # ``unbabel-comet`` 2.2.7 sets ``multiprocessing_context`` on the DataLoader
    # unconditionally; modern Torch requires ``num_workers > 0`` for that to be
    # valid. Pass ``num_workers >= 1`` (override per CLI flag if needed).
    try:
        output = model.predict(
            data,
            batch_size=batch_size,
            gpus=gpus,
            num_workers=num_workers,
        )
    except TypeError:
        # Older comet API without ``num_workers`` arg.
        output = model.predict(data, batch_size=batch_size, gpus=gpus)
    if hasattr(output, "system_score") and output.system_score is not None:
        return float(output.system_score)
    scores = output.scores if hasattr(output, "scores") else output
    if not scores:
        return 0.0
    return float(sum(scores) / len(scores))


def _cache_paths(out_dir: Path, dataset: str, src: str, tgt: str) -> tuple[Path, Path, Path]:
    d = out_dir / "cache" / dataset / direction_label(src, tgt)
    d.mkdir(parents=True, exist_ok=True)
    return d / "sources.txt", d / "hypotheses.txt", d / "references.txt"


def _write_lines(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _read_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [ln.rstrip("\n") for ln in path.read_text(encoding="utf-8").splitlines()]


def evaluate_direction(
    translator,
    dataset: str,
    src: str,
    tgt: str,
    out_dir: Path,
    max_samples: int | None,
    translate_batch_size: int,
    skip_comet: bool,
    comet_batch_size: int,
    comet_gpus: int,
    comet_num_workers: int,
    reuse_cache: bool,
    data_dir: Path,
) -> DirectionScores | None:
    label = direction_label(src, tgt)
    cache_src, cache_hyp, cache_ref = _cache_paths(out_dir, dataset, src, tgt)

    try:
        if dataset == "FLORES-101-devtest":
            sources, references = load_flores_pairs(src, tgt, max_samples, data_dir)
        elif dataset in ("IN22-Gen", "IN22-Conv"):
            sources, references = load_in22_pairs(dataset, src, tgt, max_samples)
        else:
            raise ValueError(dataset)
    except KeyError as e:
        log.warning("%s %s: skip — %s", dataset, label, e)
        return None
    except Exception as e:
        log.warning("%s %s: skip — %s", dataset, label, e)
        return None

    if not sources:
        log.warning("%s %s: no sentence pairs", dataset, label)
        return None

    if reuse_cache and cache_hyp.is_file() and len(_read_lines(cache_hyp)) == len(sources):
        hypotheses = _read_lines(cache_hyp)
        log.info("%s %s: reusing cached hypotheses (%d)", dataset, label, len(hypotheses))
    else:
        log.info("%s %s: translating %d sentences …", dataset, label, len(sources))
        hypotheses = translate_batch(translator, sources, src, tgt, translate_batch_size)
        _write_lines(cache_src, sources)
        _write_lines(cache_hyp, hypotheses)
        _write_lines(cache_ref, references)

    bleu, chrf3 = score_bleu_chrf(hypotheses, references)
    comet_val: float | None = None
    if not skip_comet:
        log.info("%s %s: COMET-22 …", dataset, label)
        comet_val = score_comet22(
            sources,
            hypotheses,
            references,
            comet_batch_size,
            comet_gpus,
            comet_num_workers,
        )

    return DirectionScores(
        dataset=dataset,
        src=src,
        tgt=tgt,
        n=len(sources),
        bleu=bleu,
        chrf3=chrf3,
        comet22=comet_val,
    )


def write_csv(path: Path, rows: list[DirectionScores]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["dataset", "src", "tgt", "n", "bleu", "chrf3", "comet22"],
        )
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))


def write_summary_md(path: Path, meta: dict, rows: list[DirectionScores]) -> None:
    lines = [
        "# onemtbig v1.0 — evaluation summary",
        "",
        f"- **Generated:** {meta['generated_at']}",
        f"- **Model:** {meta['model_id']} {meta['model_version']} ({meta['provider']})",
        f"- **Device:** {meta['device']}",
        f"- **Beam size:** {meta['beam_size']}",
        f"- **Directions:** {meta['num_directions']}",
        f"- **Datasets:** {', '.join(meta['datasets'])}",
        "",
        "## Aggregate (macro-average over directions per dataset)",
        "",
    ]
    for ds in meta["datasets"]:
        sub = [r for r in rows if r.dataset == ds]
        if not sub:
            continue
        avg_bleu = sum(r.bleu for r in sub) / len(sub)
        avg_chrf = sum(r.chrf3 for r in sub) / len(sub)
        comet_rows = [r for r in sub if r.comet22 is not None]
        line = f"- **{ds}** ({len(sub)} directions): BLEU **{avg_bleu:.2f}**, chrF3 **{avg_chrf:.2f}**"
        if comet_rows:
            avg_comet = sum(r.comet22 for r in comet_rows if r.comet22 is not None) / len(comet_rows)
            line += f", COMET-22 **{avg_comet:.4f}**"
        lines.append(line)
    lines.extend(
        [
            "",
            "## Per-direction results",
            "",
            "See `results.csv` and `results.json` for full tables.",
            "",
            "| Dataset | Src | Tgt | n | BLEU | chrF3 | COMET-22 |",
            "|---------|-----|-----|---|------|-------|----------|",
        ]
    )
    for r in sorted(rows, key=lambda x: (x.dataset, x.src, x.tgt)):
        comet_s = f"{r.comet22:.4f}" if r.comet22 is not None else "—"
        lines.append(
            f"| {r.dataset} | {r.src} | {r.tgt} | {r.n} | {r.bleu:.2f} | {r.chrf3:.2f} | {comet_s} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate IIITH onemtbig v1.0 (BLEU, chrF3, COMET-22)")
    parser.add_argument(
        "--output",
        type=Path,
        default=_REPO_ROOT / "var" / "eval" / "onemtbig-v1.0",
        help="Output directory for reports and translation cache",
    )
    parser.add_argument(
        "--datasets",
        default="IN22-Gen,IN22-Conv,FLORES-101-devtest",
        help="Comma-separated: IN22-Gen, IN22-Conv, FLORES-101-devtest",
    )
    parser.add_argument(
        "--directions",
        nargs="*",
        help="Optional subset as src-tgt (e.g. en-hi hi-en). Default: full 134-direction scope",
    )
    parser.add_argument("--max-samples", type=int, default=None, help="Cap sentences per direction")
    parser.add_argument("--translate-batch-size", type=int, default=32)
    parser.add_argument("--skip-comet", action="store_true")
    parser.add_argument("--comet-batch-size", type=int, default=8)
    parser.add_argument("--comet-gpus", type=int, default=0)
    parser.add_argument(
        "--comet-num-workers",
        type=int,
        default=2,
        help=(
            "DataLoader workers for COMET (must be >=1 with unbabel-comet 2.2.x "
            "+ Torch >=2.4; default 2)"
        ),
    )
    parser.add_argument("--reuse-cache", action="store_true", help="Skip re-translation if cache exists")
    parser.add_argument("--device", default=None, help="cpu or cuda (default: BHASHINI_DEVICE or cpu)")
    parser.add_argument("--beam-size", type=int, default=None)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=_REPO_ROOT / "var" / "eval" / "_data",
        help="Cache for FLORES-101 tarball and other downloaded assets",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    _setup_logging(args.verbose)
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    directions = _parse_directions(args.directions)

    device = args.device or os.environ.get("BHASHINI_DEVICE", "cpu")
    if args.beam_size is not None:
        os.environ["BHASHINI_BEAM_SIZE"] = str(args.beam_size)
    beam_size = int(os.environ.get("BHASHINI_BEAM_SIZE", "5"))

    from bhashini_translate.translator import Translator

    log.info("Loading onemtbig (device=%s, beam=%s) …", device, beam_size)
    translator = Translator(device=device, beam_size=beam_size)

    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir = args.data_dir.resolve()

    all_scores: list[DirectionScores] = []
    total_jobs = len(directions) * len(datasets)
    job = 0
    for src, tgt in directions:
        for dataset in datasets:
            job += 1
            log.info("[%d/%d] %s %s→%s", job, total_jobs, dataset, src, tgt)
            row = evaluate_direction(
                translator,
                dataset,
                src,
                tgt,
                out_dir,
                args.max_samples,
                args.translate_batch_size,
                args.skip_comet,
                args.comet_batch_size,
                args.comet_gpus,
                args.comet_num_workers,
                args.reuse_cache,
                data_dir,
            )
            if row:
                all_scores.append(row)

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_id": MODEL_ID,
        "model_version": MODEL_VERSION,
        "provider": MODEL_PROVIDER,
        "device": device,
        "beam_size": beam_size,
        "num_directions": len(directions),
        "datasets": datasets,
        "max_samples": args.max_samples,
        "skip_comet": args.skip_comet,
    }

    results_json = out_dir / "results.json"
    results_json.write_text(
        json.dumps({"meta": meta, "results": [asdict(r) for r in all_scores]}, indent=2),
        encoding="utf-8",
    )
    write_csv(out_dir / "results.csv", all_scores)
    write_summary_md(out_dir / "SUMMARY.md", meta, all_scores)

    log.info("Done. Wrote %s", out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
