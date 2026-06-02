# Translation process — numbered file order

Read this top-to-bottom. **Step 0** runs once when Python imports the library; **Steps 1–8** run per file (CLI or API job).

---

## Step 0 — Import time (registration, once per process)

| # | File | What happens |
|---|------|----------------|
| 0.1 | `backend/bhashini_translate/format_registry.py` | Defines empty `_REGISTRY`, `register()`, `get_handler()`. |
| 0.2 | `backend/bhashini_translate/file_formats/__init__.py` | Imports `format_registry`, then imports each `file_formats/*.py` module. |
| 0.3 | `backend/bhashini_translate/file_formats/*.py` (csv, html, json_format, …) | Each module calls `register(Handler())` so `.csv`, `.json`, … map to one class. |
| 0.4 | `backend/bhashini_translate/file_formats/pdf.py` | Registers `PdfHandler` from `bhashini_translate.pdf` (implementation in `bhashini_translate/pdf/`). |

Nothing is translated yet — only the lookup table is filled.

---

## Step 1 — Entry point (pick one)

| # | File | What happens |
|---|------|----------------|
| 1a | `backend/app.py` | HTTP: `_run_translation_job` → `translate_file(...)`. Also `POST /api/translate/json` → temp file → `translate_file`. |
| 1b | `backend/bhashini_translate/cli.py` | CLI: parses args → `translate_file` or `translate_directory`. |

---

## Step 2 — Orchestration (same for every format)

| # | File | What happens |
|---|------|----------------|
| 2.1 | `backend/bhashini_translate/pipeline.py` | `translate_file`: `get_handler(path)` → `_extract_kwargs` → first `extract` → `translate` → second `extract` (fresh ctx) → inject `target_lang` / `pdf_opts` if needed → `rebuild` → write output file. |

---

## Step 3 — Language normalization

| # | File | What happens |
|---|------|----------------|
| 3.1 | `backend/bhashini_translate/languages.py` | `normalize_lang` turns user input (name / ISO / FLORES) into canonical ISO for the model. |

---

## Step 4 — Pick the format driver

| # | File | What happens |
|---|------|----------------|
| 4.1 | `backend/bhashini_translate/format_registry.py` | `get_handler(path)` uses file extension → returns the registered `BaseHandler` instance (from `file_formats/`). |

---

## Step 5 — First extract (file → strings + context)

| # | File | What happens |
|---|------|----------------|
| 5.1 | `backend/bhashini_translate/file_formats/<driver>.py` | e.g. `json_format.JsonHandler.extract`, `csv.CsvHandler.extract`, … Builds `segments: list[str]` and opaque `context`. |
| 5.2 | **PDF only** | `bhashini_translate/pdf/handler.py` → `inplace.extract` (or `reflow.extract` if OCR path). Shared helpers: `font_mapping.py`, later `fonts.py` on rebuild. |

---

## Step 6 — Neural translation

| # | File | What happens |
|---|------|----------------|
| 6.1 | `backend/bhashini_translate/translator.py` | `Translator.translate(segments, src, tgt)` — PII-aware chunking, cache, CT2 decode. |
| 6.2 | `backend/bhashini_translate/iiith_onemtbig.py` | Language IDs, chunking, `assert_onemt_supports`, paths into the bundled model. |

---

## Step 7 — Second extract (fresh context for rebuild)

| # | File | What happens |
|---|------|----------------|
| 7.1 | `backend/bhashini_translate/pipeline.py` | Calls `handler.extract` again so PDF (and others) get a clean `context` for `rebuild`. |

---

## Step 8 — Rebuild + write

| # | File | What happens |
|---|------|----------------|
| 8.1 | `backend/bhashini_translate/file_formats/<driver>.py` | `rebuild(translated, context)` → `str` (text formats). |
| 8.2 | **PDF only** | `bhashini_translate/pdf/handler.py` → `inplace.rebuild` or `reflow.rebuild` → **bytes**. Uses `bhashini_translate/fonts.py` for PDF font resolution. |
| 8.3 | `backend/bhashini_translate/pipeline.py` | Writes file under `out_dir/<lang>/...` (text mode or binary for PDF). |

---

## Folder cheat sheet (translation-related only)

```
backend/bhashini_translate/
  format_registry.py     # Step 4 — extension lookup
  languages.py           # Step 3 — ISO normalization
  pipeline.py            # Step 2, 7, 8.3 — orchestration
  translator.py          # Step 6 — NMT
  iiith_onemtbig.py      # Step 6 — model interface
  fonts.py               # PDF fonts (Step 8.2)
  paths.py               # Repo / backend paths (JSX extractor)
  file_formats/          # Step 0.3, 5, 8 — all *.py drivers in this folder
    base.py
    csv.py, json_format.py, html.py, …
  pdf/                   # Step 5.2, 8.2 — MuPDF (handler, inplace, reflow, font_mapping)

backend/
  app.py                   # Step 1a — HTTP entry
  tools/                   # Node: extract_jsx.js (JSX/TSX)

bhashini_iiith-2/…        # Weights for Step 6 (repo root; not Python logic)
```

---

## Optional: directory mode

| # | File | What happens |
|---|------|----------------|
| D.1 | `backend/bhashini_translate/pipeline.py` | `translate_directory` walks tree, calls `translate_file` per supported file, copies other files. |

This doc is the **single map** for “which file runs in what order” for translation.
