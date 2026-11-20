"""FastAPI service: auth, per-user storage, jobs, download — **orchestrates** translation.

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
2. **Store** — save bytes under the signed-in user's ``users/<id>/1) input/``, hash for
   dedupe, insert a ``queued`` row (PostgreSQL via ``DATABASE_URL``, else SQLite).
3. **Queue** — push job id to ``_job_queue``; startup also re-queues stuck ``running``.
4. **Worker** — ``_job_worker`` pulls ids; ``asyncio.to_thread`` runs ``_run_translation_job``
   so the event loop stays free for polling clients.
5. **Translate** — ``_run_translation_job`` calls ``translate_file`` (same entry point as CLI).
6. **GET /api/jobs/{id}** — poll status, real progress %, stage, elapsed time, queue position.
7. **GET /api/jobs/{id}/download** — stream finished file with a sensible MIME type.

Every ``/api/jobs*`` and ``/api/translate/json`` route requires a login (cookie session,
see ``server/auth.py``); a job is only visible to its owner (others get 404).

See also the repo **README.md** (running the app + JSON API).
"""
from __future__ import annotations

import hashlib
import asyncio
import json
import tempfile
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Optional

import logging

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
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
from bhashini_translate import progress as _progress
from bhashini_translate.pipeline import translate_file
from bhashini_translate.translator import Translator
from sqlalchemy import and_, func, insert, select, update

from backend.server import audit, auth, db, storage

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
STORAGE_ROOT = db.STORAGE_ROOT
# Scratch space for the synchronous /api/translate/json endpoint only.
# Real jobs live under the owning user's folder (see server/storage.py).
SCRATCH_DIR = STORAGE_ROOT / "scratch"

# Result of the start-up self-check (fonts / OCR / translator), refreshed
# once at boot by _startup(). None until the first check finishes.
_self_check_result: dict[str, Any] | None = None


def _init_dirs() -> None:
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    for root in {STORAGE_ROOT, storage.INPUT_ROOT, storage.OUTPUT_ROOT, storage.LOG_ROOT}:
        (root / "users").mkdir(parents=True, exist_ok=True)


def _init_db() -> None:
    _init_dirs()
    db.init_db()
    storage.migrate_user_folders()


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
    progress_pct: float = 0.0
    stage: Optional[str] = None
    notice: Optional[str] = None
    progress: Optional[dict[str, Any]] = None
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


app = FastAPI(title="Multi-File Format Translator API", version="0.2.0")
app.include_router(auth.router)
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
    with db.begin() as con:
        con.execute(
            update(db.jobs)
            .where(db.jobs.c.status == "running")
            .values(status="queued", updated_at=time.time(), progress_pct=0.0, stage=None)
        )
        rows = con.execute(
            select(db.jobs.c.id).where(db.jobs.c.status == "queued").order_by(db.jobs.c.created_at)
        ).all()
    asyncio.create_task(_job_worker(), name="job-worker")
    # Enqueue existing queued jobs.
    for r in rows:
        await _job_queue.put(r[0])
    audit.record("app.startup", db=db.get_engine().dialect.name)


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


def _progress_for_row(row: Any, queue_position: Optional[int]) -> dict[str, Any]:
    raw = row["progress_json"]
    if raw:
        try:
            snap = json.loads(raw)
            if row["status"] == "queued":  # re-queued after a restart: stale snapshot
                return _progress.default_snapshot("queued", queue_position)
            return snap
        except ValueError:
            pass
    return _progress.default_snapshot(row["status"], queue_position)


def _job_row_to_status(row: Any) -> JobStatusResponse:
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
        with db.begin() as con:
            ahead = con.execute(
                select(func.count())
                .select_from(db.jobs)
                .where(and_(db.jobs.c.status == "queued", db.jobs.c.created_at < row["created_at"]))
            ).scalar_one()
        queue_position = int(ahead) + 1

    pct = float(row["progress_pct"] or 0.0)
    if row["status"] == "succeeded":
        pct = 100.0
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
        progress_pct=pct,
        stage=row["stage"],
        notice=row["notice"],
        progress=_progress_for_row(row, queue_position),
        # Never expose server paths to the browser.
        out_path=Path(out_path).name if out_path else None,
        download_url=download_url,
        error=row["error"],
    )


def _safe_filename(name: str) -> str:
    # Keep it simple; avoid path traversal.
    return os.path.basename(name).replace("\x00", "")


def _write_upload(user_id: str, job_id: str, upload: UploadFile) -> Path:
    """Save the upload into the user's own ``1) input/`` folder."""
    filename = _safe_filename(upload.filename or "input.bin")
    ext = Path(filename).suffix
    dst = storage.user_dirs(user_id)["input"] / f"{job_id}{ext}"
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
    work = Path(tempfile.mkdtemp(prefix="json-inline-", dir=str(SCRATCH_DIR)))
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


def _pdf_opts_dict_from_job_row(row: Any) -> dict | None:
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


def _pdf_raw_opts_dict_from_job_row(row: Any) -> dict[str, Any]:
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
    with db.begin() as con:
        con.execute(update(db.jobs).where(db.jobs.c.id == job_id).values(**fields))


class _ProgressWriter:
    """Persist the job's stage snapshot, throttled to ~2 writes/second."""

    def __init__(self, job_id: str) -> None:
        self.job_id = job_id
        self._last_t = 0.0
        self._last_sig: tuple = ()

    def __call__(self, tracker: "_progress.Tracker", force: bool = False) -> None:
        cur = tracker.current_key()
        sig = (cur, tuple(st["state"] for st in tracker.stages.values()))
        now = time.monotonic()
        if not force and sig == self._last_sig and now - self._last_t < 0.5:
            return
        self._last_t, self._last_sig = now, sig
        snap = tracker.snapshot()
        try:
            _update_job(self.job_id, progress_pct=snap["pct"], stage=cur, progress_json=json.dumps(snap))
        except Exception:
            log.exception("progress write failed for job %s", self.job_id)


def _run_translation_job(job_id: str) -> None:
    """Worker thread: load job row -> ``translate_file`` -> update DB to succeeded/failed."""
    with db.begin() as con:
        row = con.execute(select(db.jobs).where(db.jobs.c.id == job_id)).mappings().first()
    if row is None:
        return
    user_id = row["user_id"]
    if not user_id:
        _update_job(job_id, status="failed", error="Job has no owner (created before accounts existed).")
        return

    _update_job(job_id, status="running", error=None, progress_pct=0.0, stage=None, notice=None, progress_json=None)
    t0 = time.perf_counter()

    # Per-job log file inside the owner's own ``3) log/`` folder: every log
    # line from bhashini_translate (stage timings, PDF path chosen, OCR
    # warnings) for this job lands there instead of one shared server log.
    # Removed again in the `finally` so it doesn't leak onto later jobs.
    dirs = storage.user_dirs(user_id)
    job_log_path = dirs["log"] / f"{job_id}.log"
    job_handler = logging.FileHandler(job_log_path, encoding="utf-8")
    job_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    job_handler.setLevel(logging.INFO)
    pipeline_logger = logging.getLogger("bhashini_translate")
    # The logger itself defaults to WARNING, which silently dropped every INFO
    # line (the job log came out empty). Lower it for the duration of the job.
    prev_level = pipeline_logger.level
    pipeline_logger.setLevel(logging.INFO)
    pipeline_logger.addHandler(job_handler)
    job_log = logging.getLogger("bhashini_translate.job")

    src = row["src_lang"]
    tgt = row["tgt_lang"]
    writer = _ProgressWriter(job_id)
    tracker = _progress.Tracker(on_change=writer)
    tracker.mark_done("queued", t_ms=int(max(0.0, time.time() - float(row["created_at"])) * 1000))
    writer(tracker, force=True)
    try:
        input_path = storage.resolve(row["input_path"])
        out_dir = dirs["output"] / job_id
        translator = _get_translator()
        pdf_opts = _pdf_opts_dict_from_job_row(row)
        raw_pdf_opts = _pdf_raw_opts_dict_from_job_row(row)

        # OCR for scanned PDFs is stored inside `pdf_opts_json`, because the
        # jobs table has only that one column for PDF-specific knobs.
        # PDFs are profiled automatically (pdf/profile.py), so OCR is always
        # *allowed*; the profiler decides whether it is actually used.
        ocr = Path(row["orig_filename"]).suffix.lower() == ".pdf" or str(raw_pdf_opts.get("ocr", "0")) == "1"
        ocr_all = str(raw_pdf_opts.get("ocr_all", "0")) == "1"
        force_ocr = str(raw_pdf_opts.get("force_ocr", "0")) == "1"
        ocr_lang: Optional[str] = None
        if ocr or force_ocr:
            ocr_lang = tesseract_langs_all() if ocr_all else tesseract_lang_from_iso(src)
        job_log.info(
            "job=%s start input=%s src=%s tgt=%s ocr=%s ocr_all=%s force_ocr=%s",
            job_id, row["orig_filename"], src, tgt, ocr, ocr_all, force_ocr,
        )
        def _save_notice(text: str) -> None:
            job_log.warning("job=%s notice: %s", job_id, text)
            try:
                _update_job(job_id, notice=text)
            except Exception:
                log.exception("notice write failed for job %s", job_id)

        with _progress.track(tracker), _progress.listen(lambda *_a: None, _save_notice):
            written = translate_file(
                input_path=str(input_path),
                out_dir=str(out_dir),
                src=src,
                targets=[tgt],
                translator=translator,
                pdf_opts=pdf_opts,
                ocr=ocr,
                ocr_lang=ocr_lang,
                force_ocr=force_ocr,
            )
        out_path = written[tgt]
        tracker.complete()
        writer(tracker, force=True)
        t_ms = int((time.perf_counter() - t0) * 1000)
        job_log.info("job=%s succeeded total_ms=%d output=%s", job_id, t_ms, out_path)
        _update_job(
            job_id,
            status="succeeded",
            output_path=storage.to_rel(out_path),
            t_ms=t_ms,
            progress_pct=100.0,
            stage="done",
        )
        audit.record("job.succeeded", user_id=user_id, job_id=job_id, t_ms=t_ms, src=src, tgt=tgt)
        storage.append_execution_log(
            user_id,
            {"job_id": job_id, "file": row["orig_filename"], "src": src, "tgt": tgt,
             "status": "succeeded", "total_ms": t_ms},
        )
    except Exception as e:
        t_ms = int((time.perf_counter() - t0) * 1000)
        job_log.exception("job=%s failed after total_ms=%d", job_id, t_ms)
        tracker.fail(str(e))
        writer(tracker, force=True)
        _update_job(job_id, status="failed", error=str(e), t_ms=t_ms)
        audit.record("job.failed", user_id=user_id, job_id=job_id, t_ms=t_ms, error=str(e)[:500])
        try:
            storage.append_execution_log(
                user_id,
                {"job_id": job_id, "file": row["orig_filename"], "src": src, "tgt": tgt,
                 "status": "failed", "total_ms": t_ms, "error": str(e)[:300]},
            )
        except Exception:
            log.exception("could not append execution log")
    finally:
        pipeline_logger.removeHandler(job_handler)
        pipeline_logger.setLevel(prev_level)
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
            "cd docs/bhashini_iiith-2/onemtbig && python download_models.py"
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
async def translate_json(body: TranslateJsonRequest, user: dict = Depends(auth.require_user)):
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
    user: dict = Depends(auth.require_user),
):
    """Create job: validate form -> save upload -> dedupe by hash -> INSERT -> enqueue."""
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

    _init_dirs()
    user_id = user["id"]
    tmp_job_id = str(uuid.uuid4())
    upload_path = _write_upload(user_id, tmp_job_id, file)
    input_hash = _sha256(upload_path)
    orig_name = _safe_filename(file.filename or "input.bin")
    pdf_opts_json = _normalize_pdf_opts_for_upload(
        orig_name, pdf_tamil_font, pdf_fit, ocr=ocr, ocr_all=ocr_all, force_ocr=force_ocr,
    )

    # Dedupe (this user only): identical job already queued/running -> return it.
    with db.begin() as con:
        existing = con.execute(
            select(db.jobs.c.id)
            .where(
                db.jobs.c.user_id == user_id,
                db.jobs.c.input_hash == input_hash,
                db.jobs.c.src_lang == src_iso,
                db.jobs.c.tgt_lang == tgt_iso,
                db.jobs.c.model_size == model_size,
                func.coalesce(db.jobs.c.pdf_opts_json, "") == pdf_opts_json,
                db.jobs.c.status.in_(["queued", "running"]),
            )
            .order_by(db.jobs.c.created_at.desc())
            .limit(1)
        ).first()
    if existing is not None:
        upload_path.unlink(missing_ok=True)
        return {"job_id": existing[0]}

    job_id = tmp_job_id
    now = time.time()
    with db.begin() as con:
        con.execute(
            insert(db.jobs).values(
                id=job_id,
                user_id=user_id,
                created_at=now,
                updated_at=now,
                status="queued",
                src_lang=src_iso,
                tgt_lang=tgt_iso,
                model_size=model_size,
                orig_filename=orig_name,
                input_path=storage.to_rel(upload_path),
                input_hash=input_hash,
                pdf_opts_json=pdf_opts_json or None,
                progress_pct=0.0,
            )
        )
    audit.record(
        "job.created", user_id=user_id, ip=auth.client_ip(request),
        job_id=job_id, file=orig_name, src=src_iso, tgt=tgt_iso,
    )
    await _job_queue.put(job_id)
    return {"job_id": job_id}


def _owned_job(job_id: str, user: dict) -> Any:
    """Load a job only if it belongs to ``user``. Others get 404, never 403,
    so job ids can't be probed for existence."""
    with db.begin() as con:
        row = con.execute(
            select(db.jobs).where(db.jobs.c.id == job_id, db.jobs.c.user_id == user["id"])
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return row


@app.get("/api/jobs", response_model=ListJobsResponse)
def list_jobs(limit: int = 50, user: dict = Depends(auth.require_user)):
    with db.begin() as con:
        rows = con.execute(
            select(db.jobs)
            .where(db.jobs.c.user_id == user["id"])
            .order_by(db.jobs.c.created_at.desc())
            .limit(max(1, min(int(limit), 200)))
        ).mappings().all()
    return {"jobs": [_job_row_to_status(r) for r in rows]}


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
def job_status(job_id: str, user: dict = Depends(auth.require_user)):
    return _job_row_to_status(_owned_job(job_id, user))


@app.get("/api/jobs/{job_id}/download")
def job_download(job_id: str, user: dict = Depends(auth.require_user)):
    row = _owned_job(job_id, user)
    if row["status"] != "succeeded" or not row["output_path"]:
        raise HTTPException(status_code=400, detail="Job not completed")
    try:
        p = storage.resolve(row["output_path"])
    except ValueError:
        raise HTTPException(status_code=404, detail="Output file missing")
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


@app.get("/api/admin/audit")
def admin_audit(limit: int = 100, _admin: dict = Depends(auth.require_admin)):
    """Most recent master-log rows (admins only)."""
    with db.begin() as con:
        rows = con.execute(
            select(db.audit_log).order_by(db.audit_log.c.id.desc()).limit(max(1, min(int(limit), 500)))
        ).mappings().all()
    return {"events": [dict(r) for r in rows]}


# Serve the built UI (frontend/dist) from this process when it exists. Registered
# last so every /api route above keeps priority.
from backend.server import spa as _spa  # noqa: E402

_spa.mount_frontend(app, Path(os.environ.get("BHASHINI_FRONTEND_DIST", ROOT / "frontend" / "dist")))
