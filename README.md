# Multi-File Format Translator

**Intern project — RBG LABS · COERS**  
*(Centre Of Excellence for Road Safety)*

Repository: [github.com/rochitl72/multi-file-format-translator](https://github.com/rochitl72/multi-file-format-translator)

---

A document translation system (Bhashini stack) that translates the **human-readable content** of
files, source code, and PDFs into the **22 scheduled Indian languages** (and
back to English) while preserving structure, code, syntax, layout, and visual
design.

The project ships as:

- **`backend/`** — a Python translation core (`bhashini_translate` package) and
  a FastAPI service that exposes it as an HTTP API.
- **`frontend/`** — a Vite + React web UI that talks to the API.
- **`bhashini_iiith-2/`** — the IIITH **onemtbig** multilingual NMT model
  (CTranslate2 + SentencePiece) used for inference.

You can use it three ways:

1. **Web UI** — upload a file, pick a target language, download the result.
2. **HTTP API** — `POST /api/jobs` (multipart) or `POST /api/translate/json`
   (synchronous JSON-in / JSON-out).
3. **Python CLI** — `python -m bhashini_translate <file_or_directory>`.

> A deeper walkthrough of every step is in
> [`TRANSLATION_FLOW.md`](TRANSLATION_FLOW.md) and the visual map in
> [`BACKEND_TRANSLATION_ARCHITECTURE.html`](BACKEND_TRANSLATION_ARCHITECTURE.html).
> A slide deck version is in
> [`Bhashini_Code_Pipeline_Walkthrough.pptx`](Bhashini_Code_Pipeline_Walkthrough.pptx).

---

## Supported inputs

The format driver decides what is translated and what is preserved verbatim.

| Extension | What gets translated | What is preserved |
|-----------|----------------------|--------------------|
| `.txt` | Every non-blank line. | Indentation, blank lines, line endings. |
| `.md` | Headings, paragraphs, list items, quotes. | Fenced code blocks (` ``` `, `~~~`), indented (4-space / tab) code blocks. |
| `.csv`, `.tsv` | Auto-detected text columns; explicit columns via `--columns`. | Numbers, dates (ISO), URLs, emails, UUIDs, IDs, booleans; header row. |
| `.json` | String **leaves** that look like natural language. | All keys, numbers, booleans, null, tree shape and order. |
| `.html`, `.htm`, `.xhtml` | Visible text + whitelisted attrs (`alt`, `title`, `placeholder`, `aria-*`, `summary`). | `<script>`, `<style>`, `<pre><code>`, comments, doctype, tag names, all other attributes. |
| `.jsx`, `.tsx`, `.js`, `.ts` | `JSXText` between tags + string literals on whitelisted JSX props. | Identifiers, imports, expressions, `className`, `id`, `href`, `src`, `key`, `ref`, `style`, `data-*`, `on*` handlers, comments. |
| `.tex` | Natural-language text between commands. | Preamble, math (`$..$`, `\equation`, etc.), verbatim/listings, `\href`/`\url`/`\include` arguments, comments, length units. |
| `.pdf` | Per-line text spans (born-digital) or paragraphs (OCR fallback). | Images, vector graphics, tables, rules, page count and geometry; original layout preserved on the born-digital path. |
| `<directory>` | Recursively translates every supported file. | Skips `node_modules`; non-translatable files (`.css`, `.json` config, images, binaries) are copied verbatim into each per-language output tree. |

Emails, phone numbers, Aadhaar numbers, and PAN numbers are detected and
**bypass the model** (spliced back byte-for-byte) wherever the format driver
emits free-form text.

---

## Requirements

### Operating system

- **macOS** (tested on macOS 14+ on Apple Silicon and Intel),
- **Linux** (Ubuntu 22.04 / 24.04 LTS class distributions),
- **Windows** is not actively tested; WSL 2 with Ubuntu works.

### Hardware

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| CPU | 4 cores | 8+ cores |
| RAM | 8 GB | 16 GB+ (large PDFs or many concurrent jobs) |
| Disk | 4 GB free (model weights + dependencies) | 6 GB free |
| GPU | none (CPU works) | NVIDIA GPU with **CUDA 12.x** for interactive latency |

The CTranslate2 model loads into RAM (and into VRAM on GPU) on first call. A
GPU is **strongly recommended** for interactive PDF translation; CPU is fine
for short text, CSV, JSON, and the API.

### Runtimes

| Tool | Version | Purpose |
|------|---------|---------|
| **Python** | **3.10 – 3.12** (tested on 3.11) | Backend, CLI, all format drivers. |
| **Node.js** | **18 LTS or 20 LTS** | Only needed for `.jsx` / `.tsx` / `.js` / `.ts` extraction and the frontend dev server. |
| **npm** | bundled with Node | Installs frontend and JSX-extractor deps. |
| **Tesseract OCR** | 5.x | **Optional.** Only required if you pass `--ocr` for scanned PDFs. Needs the language data packs you intend to OCR (e.g. `tesseract-ocr-hin`, `tesseract-ocr-tam`). |
| **NVIDIA CUDA Toolkit + cuDNN** | CUDA 12.x | **Optional.** Only required if you set `BHASHINI_DEVICE=cuda`. |

### Python packages (installed via `requirements.txt`)

```
ctranslate2 >= 4.0          # NMT decoder (CPU or CUDA)
sentencepiece >= 0.2        # Sub-word tokenizer
beautifulsoup4 >= 4.12      # HTML / XHTML DOM walking
lxml >= 5.0                 # Parser backend for BeautifulSoup
chardet >= 5.2              # Character-encoding detection
PyMuPDF >= 1.24             # PDF read / redact / rebuild (also brings HarfBuzz)
pytesseract >= 0.3.10       # OCR bindings (optional path)
Pillow >= 10                # Image handling for OCR
tqdm >= 4.66                # CLI progress bars
fastapi >= 0.115            # HTTP service
uvicorn[standard] >= 0.30   # ASGI server
python-multipart >= 0.0.9   # File-upload support for FastAPI
```

Optional, only used to regenerate the walkthrough deck:

```
python-pptx >= 1.0          # scripts/build_walkthrough_ppt.py
```

### Node packages

- **`backend/tools/package.json`** (installed once with
  `cd backend/tools && npm install`):
  - `@babel/parser`, `@babel/traverse`, `@babel/types` — AST walking for
    JSX/TSX/JS/TS extraction.
- **`frontend/package.json`** — Vite, React 18, TypeScript, Tailwind CSS 4,
  Radix UI, React Hook Form, Recharts, etc. Installed automatically the first
  time you run `npm run dev`.

### Model weights

The model is shipped under:

```
bhashini_iiith-2/onemtbig/models/model_onemtbig/1/
  ├── onemtbig_spm.model     # SentencePiece sub-word model
  └── ct2_model/             # CTranslate2 weights (model.bin + config)
```

Combined size is several hundred megabytes. The folder is **already included in
this zip**. If you want to relocate the weights, set:

```bash
export BHASHINI_IIITH_ONEMT_DIR=/absolute/path/to/model_onemtbig/1
```

### Fonts (PDF output only)

PDF rebuild needs script-appropriate fonts. The translator auto-discovers and
caches them under `~/.cache/bhashini-translate/fonts/`. On most systems no
manual install is required. If you see PDF glyphs rendering as boxes, install:

- **Noto Sans / Noto Serif** family (covers Devanagari, Bengali, Gurmukhi,
  Gujarati, Odia, Telugu, Kannada, Malayalam),
- **Mukta Malar** or **Latha** for Tamil (or rely on the system Tamil UI font
  on macOS),
- on Linux: `sudo apt install fonts-noto fonts-noto-extra fonts-lohit-*` is a
  one-liner that covers most scripts.

---

## Installation

From the repository root:

```bash
# 0.  Clone the repository
git clone https://github.com/rochitl72/multi-file-format-translator.git
cd multi-file-format-translator
git lfs install && git lfs pull   # SentencePiece + vocab (small files)
```

**Model weights (`model.bin`, ~3.6 GB)** are not stored on GitHub because each file
must be ≤ 2 GB. Download and extract them once:

```bash
source .venv/bin/activate   # after step 1 below
cd bhashini_iiith-2/onemtbig
python download_models.py
cd ../..
```

This fetches `iiith-onemtbig.zip` from the IIITH/Bhashaverse mirror and installs
weights under `bhashini_iiith-2/onemtbig/models/model_onemtbig/1/`.

```bash
# 1.  Python environment + Python deps
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2.  JSX / TSX extractor (only needed if you translate React source)
cd backend/tools && npm install && cd ../..

# 3.  Frontend deps (only needed if you intend to run the web UI)
cd frontend && npm install && cd ..
```

> **Note for zip recipients.** Step 1 is the only required step for CLI use.
> Steps 2 and 3 are needed only if you plan to translate JSX/TSX files or use
> the web UI, respectively.

---

## Running the app (API + web UI)

One command from the repo root after the install steps above:

```bash
npm run dev
# equivalent to: bash scripts/dev.sh
```

`scripts/dev.sh` exports the right `PYTHONPATH` (`repo/` + `repo/backend/`) so
both `uvicorn` and Python imports resolve, then starts:

- **Backend**  — http://127.0.0.1:8001
  FastAPI service: jobs API, JSON translate API, downloads, OpenAPI docs at
  `/docs`.
- **Frontend** — http://127.0.0.1:5173
  Vite dev server. It proxies `/api` and `/health` to the backend, so the
  browser only ever sees a single origin.

### Manual two-terminal setup

If you prefer to run them separately (e.g. only the API on a server):

```bash
# Terminal 1 — backend
source .venv/bin/activate
export PYTHONPATH="${PWD}/backend:${PWD}"
uvicorn backend.app:app --host 127.0.0.1 --port 8001 --reload

# Terminal 2 — frontend
cd frontend && npm install && npm run dev -- --host 127.0.0.1
```

If the UI runs on another origin, set `BHASHINI_CORS_ORIGINS` (comma-separated)
on the backend before starting `uvicorn`.

---

## Using the CLI

The CLI shares the exact same translation pipeline as the API.

```bash
# PYTHONPATH must include `backend/` because the package lives there.
export PYTHONPATH="${PWD}/backend"

# English → Hindi
python -m bhashini_translate page.html --to hi --out ./out

# Hindi → English
python -m bhashini_translate notes.txt --from hi --to en --out ./out

# CSV, restricted to specific columns
python -m bhashini_translate products.csv \
    --to ta,te,bn \
    --columns product_name,short_description,customer_note \
    --out ./out

# All 22 scheduled Indian languages in one go
python -m bhashini_translate Component.jsx --to all --out ./out

# Born-digital PDF — layout-preserving output
python -m bhashini_translate document.pdf --to hi --out ./out

# Scanned PDF — OCR fallback (needs system tesseract)
python -m bhashini_translate scanned.pdf --to ta --ocr --out ./out

# Whole React project — recursive, skips node_modules, copies CSS/JSON/images verbatim
python -m bhashini_translate ./my-react-app --to hi,ta --out ./out

# Dry-run: list what would be translated, without loading the model
python -m bhashini_translate page.html --to hi --extract-only
```

Output layout:

```
out/
├── hi/sample.html
├── ta/sample.csv
├── bn/sample.csv
└── ...
```

---

## Using the HTTP API

OpenAPI docs are available at http://127.0.0.1:8001/docs once the server is
running.

### Multipart file upload (asynchronous)

```bash
curl -sS -X POST "http://127.0.0.1:8001/api/jobs" \
  -F "file=@page.html" \
  -F "to=hi" \
  -F "src=en"
# → { "job_id": "…", "status": "queued" }

curl -sS "http://127.0.0.1:8001/api/jobs/<job_id>"
# → { "status": "completed", … }

curl -OJ "http://127.0.0.1:8001/api/jobs/<job_id>/download"
```

### JSON-in / JSON-out (synchronous)

```bash
curl -sS -X POST "http://127.0.0.1:8001/api/translate/json" \
  -H "Content-Type: application/json" \
  -d '{"to":"hi","src":"en","document":{"title":"Hello","count":3}}'
# → { "src":"en", "to":"hi", "document":{ "title":"…", "count":3 } }
```

Body fields:

| Field | Required | Notes |
|-------|----------|-------|
| `to` | yes | Target ISO (`hi`, `ta`, …) or `output_language`. |
| `document` | yes | Object or array; aliases: `paste`, `payload`. |
| `src` | no | Source ISO; defaults to `en`. |
| `json_keys` | no | Restrict translation to chosen top-level keys. |

---

## Configuration (environment variables)

| Variable | Default | Effect |
|----------|---------|--------|
| `BHASHINI_IIITH_ONEMT_DIR` | `bhashini_iiith-2/onemtbig/models/model_onemtbig/1` | Override the model location. |
| `BHASHINI_DEVICE` | `cpu` | Set to `cuda` to run inference on a GPU. |
| `BHASHINI_BEAM_SIZE` | `5` | Decode beam width. `1` is roughly 3–5× faster on CPU at a small quality cost. |
| `BHASHINI_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated origins allowed by the FastAPI CORS middleware. |
| `PYTHONPATH` | — | Must include `backend/`. `scripts/dev.sh` sets it for you. |
| `BACKEND_PORT` | `8001` | Used by `scripts/dev.sh`. |
| `FRONTEND_HOST` | `127.0.0.1` | Vite bind host (also used by `scripts/dev.sh`). |

---

## Project layout

```
bhashini/
├── README.md                            # this file
├── TRANSLATION_FLOW.md                  # numbered per-file pipeline
├── BACKEND_TRANSLATION_ARCHITECTURE.html # visual code map (light-theme)
├── Bhashini_Code_Pipeline_Walkthrough.pptx
├── requirements.txt                     # Python deps
├── package.json                         # `npm run dev`  →  scripts/dev.sh
├── scripts/
│   ├── dev.sh                           # Sets PYTHONPATH; runs uvicorn + Vite
│   └── build_walkthrough_ppt.py         # Regenerates the PPTX (uses python-pptx)
├── frontend/                            # Vite + React UI (:5173 in dev)
│   ├── src/
│   │   ├── app/
│   │   │   ├── App.tsx
│   │   │   ├── lib/api.ts
│   │   │   └── components/
│   │   └── styles/
│   ├── index.html
│   └── vite.config.ts                   # /api and /health proxy to :8001
├── backend/
│   ├── app.py                           # FastAPI service · jobs API · downloads
│   ├── tools/
│   │   ├── extract_jsx.js               # Babel AST extractor (JSX/TSX/JS/TS)
│   │   └── package.json
│   └── bhashini_translate/              # CLI + pipeline + format drivers
│       ├── __main__.py · cli.py
│       ├── pipeline.py                  # extract → translate → rebuild → write
│       ├── format_registry.py           # extension  →  driver class
│       ├── translator.py                # PII guard, cache, batching
│       ├── iiith_onemtbig.py            # Model interface, language IDs
│       ├── languages.py · fonts.py · paths.py
│       ├── file_formats/                # csv · tsv · json · html · md · txt · tex · jsx · …
│       │   ├── base.py · csv.py · tsv.py · json_format.py
│       │   ├── html.py · html_document.py · htm.py · xhtml.py
│       │   ├── markdown.py · txt.py · line_text_common.py · tabular_common.py
│       │   ├── tex.py · javascript.py · typescript.py
│       │   ├── jsx.py · tsx.py · jsx_common.py
│       │   └── pdf.py
│       └── pdf/                         # MuPDF layout-preserving + OCR reflow
│           ├── handler.py · inplace.py · reflow.py · font_mapping.py
├── bhashini_iiith-2/                    # IIITH onemtbig weights (CT2 + SPM)
│   └── onemtbig/models/model_onemtbig/1/
│       ├── onemtbig_spm.model
│       └── ct2_model/model.bin
└── var/                                 # API runtime artefacts (gitignored)
    └── backend/                         # uploads/, outputs/, jobs.sqlite3
```

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---------|---------------------|
| `ModuleNotFoundError: bhashini_translate` | `PYTHONPATH` does not include `backend/`. Use `npm run dev` or set it manually. |
| First translation is very slow | Model load. Subsequent calls (and re-runs in the same process) use the in-memory cache. |
| `node: command not found` when translating `.jsx`/`.tsx` | Install Node 18+ and run `npm install` inside `backend/tools/`. |
| PDF glyphs rendered as boxes | Install Noto / Mukta Malar / Latha fonts (see *Fonts* above). |
| `tesseract is not installed` for `--ocr` | Install the system `tesseract` binary and the language data pack(s) you need. |
| `BHASHINI_DEVICE=cuda` errors | CUDA 12.x runtime + the matching CTranslate2 GPU build are required. Fall back to `cpu` to verify the rest of the pipeline. |
| CORS errors in the browser | Set `BHASHINI_CORS_ORIGINS=<your-frontend-origin>` before starting the backend. |

---

## Model evaluation (BLEU / chrF3 / COMET-22)

To generate a reproducible benchmark report for **onemtbig v1.0** (English ↔ 22
Indic + Indic↔Indic subset, IN22 + FLORES, including COMET-22), see
[`MODEL_EVALUATION.md`](MODEL_EVALUATION.md) and run `scripts/eval_onemtbig.py`.

---

## License and attributions

**Project:** Intern project — **RBG LABS · COERS** (Centre Of Excellence for Road Safety).

The IIITH onemtbig multilingual NMT model is included under its original
license; see `bhashini_iiith-2/`. Frontend third-party attributions are in
`frontend/ATTRIBUTIONS.md`. Application code in `backend/` and `frontend/` is
part of the multi-file format translator deliverable for RBG LABS.

## Accounts, database and per-user storage

Every `/api/jobs*` and `/api/translate/json` call needs a signed-in user (HttpOnly
cookie session). A job is only visible to the account that created it.

**Database.** `DATABASE_URL` selects the engine; with it unset the app uses
`var/backend/app.sqlite3`, so nothing has to be installed to run it.

```bash
# when PostgreSQL exists (tables are created on first start):
export DATABASE_URL='postgresql+psycopg://translator:SECRET@db-host:5432/translator'
```

Tables: `users`, `sessions`, `jobs`, `audit_log` (master application log: sign-ins,
job created/succeeded/failed with timings). Admins can read it at `GET /api/admin/audit`.
SQLite data is **not** migrated automatically when you switch to Postgres.

**Per-user folders** (`BHASHINI_STORAGE_ROOT`, default `var/backend/`):

```
users/<user-uuid>/1) input/    original uploads
users/<user-uuid>/2) output/   translated files, one sub-folder per job
users/<user-uuid>/3) log/      <job>.log per job + execution_log.jsonl
```

**Accounts.** The first account registered becomes admin. Settings (environment):

| Variable | Default | Meaning |
|---|---|---|
| `BHASHINI_ALLOW_REGISTRATION` | `1` | `0` closes self-sign-up; create users with the CLI |
| `BHASHINI_COOKIE_SECURE` | `0` | set `1` once served over HTTPS |
| `BHASHINI_SESSION_DAYS` | `7` | login lifetime |
| `BHASHINI_TRUST_PROXY` | `0` | `1` to read the client IP from `X-Forwarded-For` |

```bash
PYTHONPATH=.:backend python -m backend.server.manage create-user alice@example.com --admin
PYTHONPATH=.:backend python -m backend.server.manage list-users
```

Tests (no GPU/model needed): `PYTHONPATH=.:backend pytest tests`.

### PDF paragraph mode

Born-digital PDFs are translated **paragraph by paragraph** (wrapped lines re-joined, words
split by hyphens at line ends repaired) so the model sees whole sentences and the output
re-wraps naturally inside the original paragraph box. Headings, list items, table cells and
lines with different font sizes or left edges are never merged. To fall back to the old
one-segment-per-line behaviour, start the backend with `BHASHINI_PDF_PARAGRAPHS=0`; compare
the two by translating the same file once with each setting.

### Running PostgreSQL without root (shared server)

If no database server is available, a private PostgreSQL 16 can run as your own user,
listening only on a unix socket inside `~/pgdata` (mode 0700):

```bash
pip install pixeltable-pgserver          # bundles PostgreSQL, no root needed
python scripts/local_postgres.py start   # creates the 'translator' DB, prints DATABASE_URL
python scripts/local_postgres.py backup  # pg_dump into ~/pg_backups/
python scripts/local_postgres.py stop
```

Copy existing SQLite data across (safe to re-run; people sign in once more):

```bash
export DATABASE_URL='<the URL printed by start>'
PYTHONPATH=.:backend python scripts/sqlite_to_postgres.py
```

Run the tests against PostgreSQL: `TEST_DATABASE_URL=<url of an empty test database> PYTHONPATH=.:backend pytest tests`.
This is fine for development and small teams; use a managed database for real production.
