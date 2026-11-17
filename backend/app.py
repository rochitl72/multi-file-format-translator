"""FastAPI service: uploads, SQLite jobs, download — **orchestrates** translation.

This file is intentionally thin: all per-format intelligence lives in
``bhashini_translate`` (format drivers + pipeline). PDF-specific MuPDF code lives in
``bhashini_translate/pdf/``.

---------------------------------------------------------------------------
HTTP (for walkthroughs)
---------------------------------------------------------------------------
* **POST /api/jobs** — multipart upload + language fields + optional PDF tuning; then poll/download.
* **POST /api/translate/json** — JSON body (pasted content + target language); synchronous translated JSON (no job queue). See README **JSON translate API** section.

Job lifecycle for ``/api/jobs`` only
---------------------------------------------------------------------------
1. **POST /api/jobs** — multipart upload + language fields + optional PDF tuning.
2. **Store** — save bytes under ``var/backend/uploads/``, hash for dedupe, insert
   SQLite row ``queued``.
3. **Queue** — push job id to ``_job_queue``; startup also re-queues stuck ``running``.
4. **Worker** — ``_job_worker`` pulls ids; ``asyncio.to_thread`` runs ``_run_translation_job``
   so the event loop stays free for polling clients.
5. **Translate** — ``_run_translation_job`` calls ``translate_file`` (same entry point as CLI).
6. **GET /api/jobs/{id}** — poll status, elapsed time, queue position.
7. **GET /api/jobs/{id}/download** — stream finished file with a sensible MIME type.

See also the repo **README.md** (running the app + JSON API).
"""
from __future__ import annotations

import hashlib
import asyncio
import json
import tempfile
import os
import shutil
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Optional

import logging

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from bhashini_translate.languages import (
    SCHEDULED_LANGUAGES,
    ENGLISH,
    normalize_lang,
    tesseract_lang_from_iso,
    tesseract_langs_all,
)
from bhashini_translate.pipeline import translate_file
from bhashini_translate.translator import Translator

MODEL_ID = Translator.MODEL_ID

# ---------------------------------------------------------------------------
# Shared, warm Translator — loaded exactly once per server process instead
# of once per job. Constructing a Translator is cheap; its _ensure_loaded()
# call is not (it reads the CT2 model + SentencePiece model off disk and
# moves weights onto the GPU), so every job used to pay that cost again.
# _startup() below calls _get_translator() eagerly so the first real job
# doesn't pay it either. Guarded by a lock because jobs run via
# asyncio.to_thread (job worker thread) while /api/translate/json runs on
# the event loop thread; either can be the one that triggers first load.
# ---------------------------------------------------------------------------
import threading as _threading

_translator_lock = _threading.Lock()
_translator: Translator | None = None


def _get_translator() -> Translator:
    global _translator
    if _translator is None:
        with _translator_lock:
            if _translator is None:
                t = Translator()
                t._ensure_loaded()
                _translator = t
    return _translator


ROOT = Path(__file__).resolve().parents[1]
STORAGE_ROOT = ROOT / "var" / "backend"
UPLOADS_DIR = STORAGE_ROOT / "uploads"
OUTPUTS_DIR = STORAGE_ROOT / "outputs"
JOB_LOGS_DIR = STORAGE_ROOT / "job_logs"
DB_PATH = STORAGE_ROOT / "jobs.sqlite3"

# Result of the start-up self-check (fonts / OCR / translator), refreshed
# once at boot by _startup(). None until the first check finishes.
_self_check_result: dict[str, Any] | None = None


def _init_dirs() -> None:
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    JOB_LOGS_DIR.mkdir(parents=True, exist_ok=True)


def _db() -> sqlite3.Connection:
    _init_dirs()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def _init_db() -> None:
    with _db() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY,
              created_at REAL NOT NULL,
              updated_at REAL NOT NULL,
              status TEXT NOT NULL,
              src_lang TEXT NOT NULL,
              tgt_lang TEXT NOT NULL,
              model_size TEXT NOT NULL,
              orig_filename TEXT NOT NULL,
              input_path TEXT NOT NULL,
              input_hash TEXT,
              output_path TEXT,
              error TEXT,
              t_ms INTEGER,
              pdf_opts_json TEXT
            );
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at DESC);")
        # Backfill column if DB existed before we added input_hash.
        try:
            con.execute("ALTER TABLE jobs ADD COLUMN input_hash TEXT;")
        except sqlite3.OperationalError:
            pass
        try:
            con.execute("ALTER TABLE jobs ADD COLUMN pdf_opts_json TEXT;")
        except sqlite3.OperationalError:
            pass
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_jobs_dedupe ON jobs(input_hash, src_lang, tgt_lang, model_size, status);"
        )


class CreateJobResponse(BaseModel):
    job_id: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: Literal["queued", "running", "succeeded", "failed"]
    created_at: float
    updated_at: float
    src_lang: str
    tgt_lang: str
    model_size: str
    orig_filename: str
    t_ms: Optional[int] = None
    elapsed_ms: Optional[int] = None
    queue_position: Optional[int] = None
    out_path: Optional[str] = None
    download_url: Optional[str] = None
    error: Optional[str] = None


class ListJobsResponse(BaseModel):
    jobs: list[JobStatusResponse]


class LanguagesResponse(BaseModel):
    languages: list[dict]


class ModelSizesResponse(BaseModel):
    model_sizes: list[dict]


class TranslateJsonRequest(BaseModel):
    """Translate string values inside JSON (same rules as ``.json`` file jobs).

    **Paste-friendly keys:** use ``output_language`` (or ``to``) for the target
    ISO code, and ``paste`` / ``document`` / ``content`` for the JSON payload.
    """

    model_config = ConfigDict(populate_by_name=True)

    src: str = Field(
        default="en",
        description="Source language ISO code (default English).",
        validation_alias=AliasChoices("src", "source", "from", "input_language"),
    )
    to: str = Field(
        ...,
        description="Target language ISO code (see GET /api/languages).",
        validation_alias=AliasChoices(
            "to", "tgt", "target", "output_language", "output_lang", "lang"
        ),
    )
    document: dict[str, Any] | list[Any] | str = Field(
        ...,
        description="JSON object/array, or a JSON string you paste from a file.",
        validation_alias=AliasChoices(
            "document", "content", "json", "paste", "payload", "body"
        ),
    )
    json_keys: Optional[list[str]] = Field(
        None,
        description="If set, only translate under these top-level object keys (root must be a JSON object).",
    )


class TranslateJsonResponse(BaseModel):
    src: str
    to: str
    document: Any


app = FastAPI(title="Bhashini Translator API", version="0.1.0")
log = logging.getLogger("backend")

# Simple in-process job queue so translation work doesn't block the event loop.
_job_queue: "asyncio.Queue[str]" = asyncio.Queue()

def _cors_origins() -> list[str]:
    raw = os.environ.get("BHASHINI_CORS_ORIGINS", "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    return [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]


# Local dev: Vite (default :5173); override with BHASHINI_CORS_ORIGINS=comma,separated
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup():
    _init_dirs()
    _init_db()
    # Load + warm the shared Translator now, in a thread, so the model is
    # already resident (and on the GPU, if BHASHINI_DEVICE=cuda) before the
    # first job or request arrives rather than on it.
    global _self_check_result
    try:
        await asyncio.to_thread(_get_translator)
        log.info("Translator warmed at startup (device=%s)", _get_translator().device)
    except Exception:
        log.exception(
            "Translator failed to warm at startup; it will load lazily on "
            "the first job instead (and that job will be slower)."
        )
    # Fonts resolve, OCR recognises a sample, the model answers a test
    # string — fail loud in the logs and in /api/health instead of letting
    # the first real job hit a vague error (this is exactly how the
    # "Could not obtain a font" and zero-OCR-words bugs this session fixed
    # first surfaced in the field).
    try:
        from bhashini_translate.selfcheck import run_self_check

        _self_check_result = await asyncio.to_thread(run_self_check, _get_translator())
    except Exception:
        log.exception("Self-check itself crashed (not just failed) at startup.")
        _self_check_result = {"ok": False, "error": "self-check crashed; see logs"}
    # Recover from crashes/reloads: move any in-progress jobs back to queued.
    with _db() as con:
        con.execute(
            "UPDATE jobs SET status='queued', updated_at=? WHERE status='running'",
            (time.time(),),
        )
        rows = con.execute(
            "SELECT id FROM jobs WHERE status='queued' ORDER BY created_at ASC"
        ).fetchall()
    asyncio.create_task(_job_worker(), name="job-worker")
    # Enqueue existing queued jobs.
    for r in rows:
        await _job_queue.put(r["id"])


async def _job_worker():
    """Step 1: await job id from queue. Step 2: run translation in a thread pool."""
    while True:
        job_id = await _job_queue.get()
        try:
            # Run translation in a thread to avoid blocking the event loop.
            await asyncio.to_thread(_run_translation_job, job_id)
        except Exception as e:
            # Best-effort mark failed.
            try:
                _update_job(job_id, status="failed", error=str(e))
            except Exception:
                pass
        finally:
            _job_queue.task_done()


def _job_row_to_status(row: sqlite3.Row) -> JobStatusResponse:
    out_path = row["output_path"]
    download_url = f"/api/jobs/{row['id']}/download" if out_path else None
    now = time.time()
    elapsed_ms: Optional[int]
    if row["status"] == "succeeded" and row["t_ms"] is not None:
        elapsed_ms = int(row["t_ms"])
    else:
        elapsed_ms = int(max(0.0, (now - float(row["created_at"])) * 1000))

    queue_position: Optional[int] = None
    if row["status"] == "running":
        queue_position = 0
    elif row["status"] == "queued":
        with _db() as con:
            ahead = con.execute(
                """
                SELECT COUNT(*) AS c
                FROM jobs
                WHERE status='queued' AND created_at < ?
                """,
                (row["created_at"],),
            ).fetchone()["c"]
        queue_position = int(ahead) + 1

    return JobStatusResponse(
        job_id=row["id"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        src_lang=row["src_lang"],
        tgt_lang=row["tgt_lang"],
        model_size=row["model_size"],
        orig_filename=row["orig_filename"],
        t_ms=row["t_ms"],
        elapsed_ms=elapsed_ms,
        queue_position=queue_position,
        out_path=out_path,
        download_url=download_url,
        error=row["error"],
    )


def _safe_filename(name: str) -> str:
    # Keep it simple; avoid path traversal.
    return os.path.basename(name).replace("\x00", "")


def _write_upload(job_id: str, upload: UploadFile) -> Path:
    _init_dirs()
    filename = _safe_filename(upload.filename or "input.bin")
    ext = Path(filename).suffix
    dst = UPLOADS_DIR / f"{job_id}{ext}"
    with dst.open("wb") as f:
        shutil.copyfileobj(upload.file, f)
    return dst


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


_PDF_FIT_OPTS = frozenset({"standard", "gentle"})


def _normalize_pdf_opts_for_upload(
    filename: str,
    pdf_tamil_font: Optional[str],
    pdf_fit: Optional[str],
    ocr: bool = False,
    ocr_all: bool = False,
    force_ocr: bool = False,
) -> str:
    """JSON object stored on the job row; only PDF inputs use non-empty opts."""
    _ = pdf_tamil_font  # ignored: Tamil PDFs always use Latha / system UI (see fonts.pdf_font_for_style)
    if Path(filename).suffix.lower() != ".pdf":
        return ""
    opts: dict[str, str] = {}
    fit = (pdf_fit or "standard").strip().lower()
    if fit in _PDF_FIT_OPTS:
        opts["pdf_fit"] = fit
    else:
        opts["pdf_fit"] = "standard"

    # OCR options. Stored as strings so older SQLite rows stay compatible
    # (and so we don't have to migrate the jobs table schema).
    if ocr or force_ocr:
        opts["ocr"] = "1"
        if ocr_all:
            opts["ocr_all"] = "1"
        if force_ocr:
            opts["force_ocr"] = "1"
    return json.dumps(opts, sort_keys=True)


def _translate_json_sync(
    document: dict[str, Any] | list[Any] | str,
    src: str,
    tgt: str,
    json_keys: Optional[list[str]],
) -> Any:
    """Run the JSON format driver on an in-memory document; return parsed translated JSON."""
    if isinstance(document, str):
        text = document.strip()
        if not text:
            raise ValueError("document is empty")
        try:
            json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in document string: {e}") from e
    else:
        text = json.dumps(document, ensure_ascii=False)

    _init_dirs()
    work = Path(tempfile.mkdtemp(prefix="json-inline-", dir=str(OUTPUTS_DIR)))
    in_path = work / "input.json"
    try:
        in_path.write_text(text + ("" if text.endswith("\n") else "\n"), encoding="utf-8")
        translator = _get_translator()
        keys = json_keys if json_keys else None
        written = translate_file(
            str(in_path),
            str(work),
            src,
            [tgt],
            translator=translator,
            json_keys=keys,
        )
        out_path = Path(written[tgt])
        return json.loads(out_path.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _pdf_opts_dict_from_job_row(row: sqlite3.Row) -> dict | None:
    raw = row["pdf_opts_json"] if row["pdf_opts_json"] else ""
    if not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    out: dict[str, str] = {}
    fit = str(data.get("pdf_fit", "standard")).strip().lower()
    if fit in _PDF_FIT_OPTS:
        out["pdf_fit"] = fit
    return out or None


def _pdf_raw_opts_dict_from_job_row(row: sqlite3.Row) -> dict[str, Any]:
    """Parse the `pdf_opts_json` column into a dict (or empty dict)."""
    raw = row["pdf_opts_json"] if row["pdf_opts_json"] else ""
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _update_job(job_id: str, **fields) -> None:
    fields["updated_at"] = time.time()
    cols = ", ".join([f"{k}=?" for k in fields.keys()])
    vals = list(fields.values()) + [job_id]
    with _db() as con:
        con.execute(f"UPDATE jobs SET {cols} WHERE id=?", vals)


def _run_translation_job(job_id: str) -> None:
    """Worker thread: load job row → ``translate_file`` → update SQLite to succeeded/failed."""
    with _db() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return

    _update_job(job_id, status="running", error=None)
    t0 = time.perf_counter()

    # Per-job log file: every log.info/.warning from bhashini_translate
    # (extraction/translation stage timings, which PDF path handler.py
    # routed to, OCR warnings, etc.) during this job lands in its own file
    # instead of being interleaved with every other job in the shared
    # server log — see JOB_LOGS_DIR. Removed again in the `finally` below
    # so it doesn't leak onto later, unrelated jobs.
    job_log_path = JOB_LOGS_DIR / f"{job_id}.log"
    job_handler = logging.FileHandler(job_log_path, encoding="utf-8")
    job_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    job_handler.setLevel(logging.INFO)
    pipeline_logger = logging.getLogger("bhashini_translate")
    pipeline_logger.addHandler(job_handler)
    job_log = logging.getLogger("bhashini_translate.job")

    try:
        input_path = row["input_path"]
        src = row["src_lang"]
        tgt = row["tgt_lang"]
        out_dir = str(OUTPUTS_DIR / job_id)
        translator = _get_translator()
        pdf_opts = _pdf_opts_dict_from_job_row(row)
        raw_pdf_opts = _pdf_raw_opts_dict_from_job_row(row)

        # OCR for scanned PDFs is stored inside `pdf_opts_json`, because the
        # jobs table already has only that one column for PDF-specific knobs.
        ocr = str(raw_pdf_opts.get("ocr", "0")) == "1"
        ocr_all = str(raw_pdf_opts.get("ocr_all", "0")) == "1"
        force_ocr = str(raw_pdf_opts.get("force_ocr", "0")) == "1"
        ocr_lang: Optional[str] = None
        if ocr or force_ocr:
            ocr_lang = tesseract_langs_all() if ocr_all else tesseract_lang_from_iso(src)
        job_log.info(
            "job=%s start input=%s src=%s tgt=%s ocr=%s ocr_all=%s force_ocr=%s",
            job_id, input_path, src, tgt, ocr, ocr_all, force_ocr,
        )
        written = translate_file(
            input_path=input_path,
            out_dir=out_dir,
            src=src,
            targets=[tgt],
            translator=translator,
            pdf_opts=pdf_opts,
            ocr=ocr,
            ocr_lang=ocr_lang,
            force_ocr=force_ocr,
        )
        out_path = written[tgt]
        t_ms = int((time.perf_counter() - t0) * 1000)
        job_log.info("job=%s succeeded total_ms=%d output=%s", job_id, t_ms, out_path)
        _update_job(job_id, status="succeeded", output_path=out_path, t_ms=t_ms)
    except Exception as e:
        t_ms = int((time.perf_counter() - t0) * 1000)
        job_log.exception("job=%s failed after total_ms=%d", job_id, t_ms)
        _update_job(job_id, status="failed", error=str(e))
    finally:
        pipeline_logger.removeHandler(job_handler)
        job_handler.close()


@app.get("/api/health")
def health():
    from bhashini_translate.iiith_onemtbig import default_model_version_dir

    model_dir = default_model_version_dir()
    model_bin = model_dir / "ct2_model" / "model.bin"
    spm = model_dir / "onemtbig_spm.model"
    weights_ok = model_bin.is_file() and spm.is_file()
    self_check_ok = _self_check_result is None or _self_check_result.get("ok", False)
    return {
        "ok": weights_ok and self_check_ok,
        "model_weights_ready": weights_ok,
        "model_dir": str(model_dir),
        "hint": None
        if weights_ok
        else (
            "CTranslate2 weights missing. Run: "
            "cd bhashini_iiith-2/onemtbig && python download_models.py"
        ),
        # Fonts / OCR / translator self-check from start-up (see
        # bhashini_translate/selfcheck.py). None if the server hasn't
        # finished its startup event yet.
        "self_check": _self_check_result,
    }


@app.get("/api/languages", response_model=LanguagesResponse)
def languages():
    langs = [{"iso": ENGLISH[0], "name": ENGLISH[1], "flores": ENGLISH[2]}]
    langs += [{"iso": iso, "name": name, "flores": flores} for iso, name, flores in SCHEDULED_LANGUAGES]
    return {"languages": langs}


@app.get("/api/model-sizes", response_model=ModelSizesResponse)
def model_sizes():
    return {
        "model_sizes": [
            {
                "id": MODEL_ID,
                "label": "IIITH onemtbig",
                "notes": "CTranslate2 multilingual NMT from bhashini_iiith-2 (GPU recommended; CPU supported).",
            },
        ]
    }


@app.post("/api/translate/json", response_model=TranslateJsonResponse)
async def translate_json(body: TranslateJsonRequest):
    """Translate human-readable string values inside JSON (synchronous; no job queue).

    **Request:** JSON with target language (``to`` or ``output_language``, etc.) and
    payload (``document`` or ``paste``, etc.). See repo **README.md** (JSON translate API).

    **Response:** ``{ "src", "to", "document" }`` with the same JSON shape, strings translated.
    """
    try:
        src_iso = normalize_lang(body.src)
        tgt_iso = normalize_lang(body.to)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    try:
        out = await asyncio.to_thread(
            _translate_json_sync,
            body.document,
            src_iso,
            tgt_iso,
            body.json_keys,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        log.exception("translate_json failed")
        raise HTTPException(status_code=500, detail=str(e)) from e

    return TranslateJsonResponse(src=src_iso, to=tgt_iso, document=out)


@app.post("/api/jobs", response_model=CreateJobResponse)
async def create_job(
    request: Request,
    file: UploadFile = File(...),
    to: Optional[str] = Form(None),
    src: Optional[str] = Form("en"),
    model_size: Optional[str] = Form(None),
    pdf_tamil_font: Optional[str] = Form("auto"),
    pdf_fit: Optional[str] = Form("standard"),
    ocr: bool = Form(False),
    ocr_all: bool = Form(False),
    force_ocr: bool = Form(False),
):
    """Create job: validate form → save upload → dedupe by hash → INSERT → enqueue."""
    # Debug/compat: some clients may post different field names.
    if not to:
        form = await request.form()
        # Try fallbacks commonly used in UIs.
        to = str(form.get("tgt") or form.get("target") or form.get("toLang") or "").strip() or None
        if not to:
            log.warning("Missing 'to' field. Form keys=%s", sorted(list(form.keys())))
            raise HTTPException(status_code=422, detail="Missing required form field: to")
    if not src:
        src = "en"
    # Single bundled checkpoint; ignore legacy client values (200m / 1b).
    model_size = MODEL_ID

    try:
        src_iso = normalize_lang(src)
        tgt_iso = normalize_lang(to)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    _init_db()
    tmp_job_id = str(uuid.uuid4())
    upload_path = _write_upload(tmp_job_id, file)
    input_hash = _sha256(upload_path)

    # Dedupe: if an identical job is already queued/running, return it.
    with _db() as con:
        pdf_opts_json = _normalize_pdf_opts_for_upload(
            _safe_filename(file.filename or "input.bin"),
            pdf_tamil_font,
            pdf_fit,
            ocr=ocr,
            ocr_all=ocr_all,
            force_ocr=force_ocr,
        )
        existing = con.execute(
            """
            SELECT * FROM jobs
            WHERE input_hash=? AND src_lang=? AND tgt_lang=? AND model_size=?
              AND IFNULL(pdf_opts_json, '')=?
              AND status IN ('queued','running')
            ORDER BY created_at DESC LIMIT 1
            """,
            (input_hash, src_iso, tgt_iso, model_size, pdf_opts_json),
        ).fetchone()
        if existing is not None:
            # Cleanup unused upload; job already in progress.
            try:
                upload_path.unlink(missing_ok=True)  # type: ignore[arg-type]
            except Exception:
                pass
            return {"job_id": existing["id"]}

    job_id = tmp_job_id

    now = time.time()
    pdf_opts_json = _normalize_pdf_opts_for_upload(
        _safe_filename(file.filename or "input.bin"),
        pdf_tamil_font,
        pdf_fit,
        ocr=ocr,
        ocr_all=ocr_all,
        force_ocr=force_ocr,
    )
    with _db() as con:
        con.execute(
            """
            INSERT INTO jobs (id, created_at, updated_at, status, src_lang, tgt_lang, model_size, orig_filename, input_path, input_hash, pdf_opts_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                now,
                now,
                "queued",
                src_iso,
                tgt_iso,
                model_size,
                _safe_filename(file.filename or "input.bin"),
                str(upload_path),
                input_hash,
                pdf_opts_json or None,
            ),
        )

    await _job_queue.put(job_id)
    return {"job_id": job_id}


@app.get("/api/jobs", response_model=ListJobsResponse)
def list_jobs(limit: int = 50):
    with _db() as con:
        rows = con.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
    return {"jobs": [_job_row_to_status(r) for r in rows]}


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
def job_status(job_id: str):
    with _db() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_row_to_status(row)


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str):
    with _db() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if row["status"] != "succeeded" or not row["output_path"]:
        raise HTTPException(status_code=400, detail="Job not completed")
    p = Path(row["output_path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="Output file missing")
    # Correct MIME lets browsers render PDF in <iframe> / <object> (octet-stream often shows blank).
    ext = p.suffix.lower()
    media = {
        ".pdf": "application/pdf",
        ".html": "text/html; charset=utf-8",
        ".htm": "text/html; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
        ".csv": "text/csv; charset=utf-8",
        ".tsv": "text/tab-separated-values; charset=utf-8",
        ".tex": "application/x-tex; charset=utf-8",
    }.get(ext, "application/octet-stream")
    return FileResponse(path=str(p), filename=p.name, media_type=media)

