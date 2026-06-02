"""CLI entry point.

Examples
--------
    # Single file -> Hindi
    python -m bhashini_translate input.html --to hi --out ./out

    # Multiple targets
    python -m bhashini_translate input.txt --to hi,ta,bn,mr --out ./out

    # Indic source -> English
    python -m bhashini_translate notes.txt --from hi --to en --out ./out

    # CSV with explicit columns
    python -m bhashini_translate products.csv --to ta --columns name,description

    # All 22 Indian languages
    python -m bhashini_translate page.html --to all --out ./out

    # PDF (born-digital). OCR fallback for scanned pages: --ocr
    python -m bhashini_translate book.pdf --to hi --out ./out

    # Whole React project (recursive). Skips node_modules etc by default.
    python -m bhashini_translate ./my-react-app --to hi,ta --out ./out
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from .languages import all_indic_isos, normalize_lang, tesseract_langs_all
from .pipeline import translate_file, translate_directory
from .translator import Translator


def _expand_targets(arg: str) -> list[str]:
    if arg.strip().lower() == "all":
        return all_indic_isos()
    return [t.strip() for t in arg.split(",") if t.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="bhashini-translate",
        description="Translate files using the IIITH onemtbig model (CTranslate2).",
    )
    p.add_argument("inputs", nargs="+", help="Input file(s).")
    p.add_argument("--from", dest="src", default="en",
                   help="Source language ISO/name/FLORES (default: en).")
    p.add_argument("--to", dest="targets", required=True,
                   help="Comma-separated target languages, or 'all' for all 22.")
    p.add_argument("--out", default="./out", help="Output root directory.")
    p.add_argument("--columns", default=None,
                   help="(CSV only) comma-separated column names to translate. "
                        "Default: auto-detect text columns.")
    p.add_argument(
        "--json-keys",
        default=None,
        help="(JSON only) comma-separated top-level object keys whose subtrees "
        "are translated. Default: all translatable string values.",
    )
    p.add_argument("--batch-size", type=int, default=16, help="(Reserved) legacy batch hint.")
    p.add_argument(
        "--device",
        default=os.environ.get("BHASHINI_DEVICE", "cpu"),
        choices=["cpu", "cuda"],
        help="Device for CTranslate2 (default: cpu, or BHASHINI_DEVICE).",
    )
    p.add_argument(
        "--model-dir",
        default=None,
        help="Path to Triton model version dir (…/model_onemtbig/1/). "
        "Default: bhashini_iiith-2/… or BHASHINI_IIITH_ONEMT_DIR.",
    )
    p.add_argument("--extract-only", action="store_true",
                   help="Print extracted segments and exit (no translation).")
    # PDF-specific
    p.add_argument("--ocr", action="store_true",
                   help="(PDF only) OCR pages with no extractable text via Tesseract.")
    p.add_argument(
        "--ocr-all",
        action="store_true",
        help="(PDF only) OCR scanned PDFs using Tesseract trained data for all 22 supported languages (plus English).",
    )
    p.add_argument(
        "--ocr-lang",
        default=None,
        help="(PDF only) Tesseract -l value (plus-separated). Example: 'eng+hin+tam'.",
    )
    p.add_argument(
        "--force-ocr",
        action="store_true",
        help="(PDF only) Always OCR — ignore digital text in the PDF. Use this when "
             "the PDF visually shows Indic text but the digital text is garbled "
             "(legacy non-Unicode fonts).",
    )
    p.add_argument("--pdf-page-size", default="A4",
                   help="(PDF output) Named page size: A4, A5, Letter, Legal, ...")
    p.add_argument("--pdf-font-size", type=float, default=11.0,
                   help="(PDF output) Body font size in points.")
    # Project-mode
    p.add_argument("--no-copy-unsupported", action="store_true",
                   help="(Directory mode) Do NOT copy non-translatable files into "
                        "the per-language output. Default is to copy them so the "
                        "output is a working project mirror.")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(message)s",
    )

    targets = _expand_targets(args.targets)
    columns = [c.strip() for c in args.columns.split(",")] if args.columns else None
    json_keys = (
        [k.strip() for k in args.json_keys.split(",") if k.strip()]
        if args.json_keys
        else None
    )

    translator = None
    if not args.extract_only:
        translator = Translator(
            device=args.device,
            batch_size=args.batch_size,
            model_dir=args.model_dir,
        )

    pdf_opts = {"page_size": args.pdf_page_size, "font_size": args.pdf_font_size}

    # OCR language selection: only used when --ocr or --force-ocr is set.
    ocr_lang: str | None = None
    if args.ocr or args.force_ocr:
        if args.ocr_all:
            ocr_lang = tesseract_langs_all()
        elif args.ocr_lang:
            ocr_lang = args.ocr_lang

    for inp in args.inputs:
        path = Path(inp)
        if path.is_dir():
            # ---- React-project / directory mode --------------------------
            result = translate_directory(
                input_dir=str(path),
                out_dir=args.out,
                src=args.src,
                targets=targets,
                translator=translator,
                columns=columns,
                extract_only=args.extract_only,
                pdf_opts=pdf_opts,
                ocr=args.ocr,
                ocr_lang=ocr_lang,
                force_ocr=args.force_ocr,
                copy_unsupported=not args.no_copy_unsupported,
                json_keys=json_keys,
            )
            if args.extract_only:
                extracted = result["__extracted__"]  # type: ignore
                total = sum(len(v) for v in extracted.values())
                print(f"\n=== {inp}/  ({len(extracted)} files, {total} segments) ===")
                for fpath, segs in extracted.items():
                    print(f"\n--- {fpath} ({len(segs)} segments) ---")
                    for i, s in enumerate(segs, 1):
                        print(f"  [{i:>3}] {s!r}")
            else:
                for lang, paths in result.items():
                    print(f"{inp}/  ->  [{lang}]  {len(paths)} files written under {args.out}/{lang}/")
            continue

        if not path.is_file():
            print(f"skip: {inp} (not a file or directory)", file=sys.stderr)
            continue
        result = translate_file(
            input_path=inp,
            out_dir=args.out,
            src=args.src,
            targets=targets,
            translator=translator,
            columns=columns,
            extract_only=args.extract_only,
            pdf_opts=pdf_opts,
            ocr=args.ocr,
            ocr_lang=ocr_lang,
            force_ocr=args.force_ocr,
            json_keys=json_keys,
        )
        if args.extract_only:
            print(f"\n=== {inp} ({len(result['__extracted__'])} segments) ===")
            for i, s in enumerate(result["__extracted__"], 1):
                print(f"[{i:>3}] {s!r}")
        else:
            for lang, p_out in result.items():
                print(f"{inp}  ->  [{lang}]  {p_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
