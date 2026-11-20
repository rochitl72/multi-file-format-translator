# Deployment guide

The app is three folders: `frontend/` (React UI), `backend/` (API + translation) and `db/`
(PostgreSQL data + per-user files). In production one process (`uvicorn`) serves both the API and the
built UI on a single port.

## What the host needs

| Need | Notes |
|---|---|
| Linux, NVIDIA GPU + driver | CUDA/cuDNN libraries come from pip (`nvidia-*` packages) |
| Python 3.11 and Node.js 20 | `backend/environment.yml` (micromamba/conda) or install both yourself |
| Tesseract 5 + language data | `TESSDATA_PREFIX` must point at a folder with `eng.traineddata` and the Indic packs (`tam`, `hin`, …) |
| Model weights | the `onemtbig` CTranslate2 folder; set `BHASHINI_IIITH_ONEMT_DIR` to `…/model_onemtbig/1` |
| PostgreSQL 14+ (recommended) | or leave `DATABASE_URL` unset to use the bundled no-root Postgres / SQLite |

## One-time setup

```bash
# 1. Python packages (inside a Python 3.11 environment)
pip install -r backend/requirements.txt

# 2. Build the UI  ->  frontend/dist
bash frontend/build.sh

# 3. Create the first account (the first account is the administrator)
PYTHONPATH=.:backend python -m backend.server.manage create-user you@example.org --username yourname --admin
```

## Start

```bash
bash backend/start_backend.sh        # serves the API and the UI on http://127.0.0.1:8001
```

Keep it running with tmux, systemd (`docs/deploy/translator.service`) or your process manager. Run
exactly **one** worker: the job queue and the loaded model live inside the process.

### Settings (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | local Postgres in `db/postgres` | e.g. `postgresql+psycopg://user:pass@host:5432/translator` |
| `BHASHINI_IIITH_ONEMT_DIR` | `<MFT_HOME>/model/onemtbig/models/model_onemtbig/1` | model folder |
| `STORAGE_ROOT` (alias `BHASHINI_STORAGE_ROOT`) | `db/storage` | base folder for per-user uploads, outputs and logs |
| `INPUT_ROOT` / `OUTPUT_ROOT` / `LOG_ROOT` | `STORAGE_ROOT` | optional: put originals, translated files and logs on separate disks/shares |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSLMODE` | unset | external PostgreSQL, alternative to `DATABASE_URL` |
| `BHASHINI_FRONTEND_DIST` | `frontend/dist` | built UI to serve |
| `BACKEND_HOST` / `BACKEND_PORT` | `127.0.0.1` / `8001` | bind address / port |
| `BHASHINI_COOKIE_SECURE` | `0` | **set to `1` when served over HTTPS** |
| `BHASHINI_ALLOW_REGISTRATION` | `1` | `0` closes public sign-up (create users with `manage create-user`) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | proxy addresses whose `X-Forwarded-*` headers are trusted |

## Behind nginx (HTTPS, a real hostname)

Use `docs/deploy/nginx.conf`. It terminates TLS, forwards to `127.0.0.1:8001`, allows large uploads and
long-running requests. Then start the backend with `BHASHINI_COOKIE_SECURE=1`.

## Health, backups, updates

- Health: `GET /api/health` returns `"ok": true` and a self-check of fonts, OCR and the model.
- Backups: `python db/local_postgres.py backup` (bundled Postgres) or your own `pg_dump`; also back up
  `db/storage/`.
- Update: pull the new code, `pip install -r backend/requirements.txt`, `bash frontend/build.sh`, restart.
  New database columns are added automatically at start.
- Tests: `PYTHONPATH=.:backend pytest backend/tests`.


## Database and storage config (`db/dbconfig.env`)

All database and path settings live in one file. Copy the template and edit it:

```bash
cp db/dbconfig.example.env db/dbconfig.env
nano db/dbconfig.env          # DB_HOST/DB_NAME/DB_USER/DB_PASSWORD, STORAGE_ROOT or INPUT/OUTPUT/LOG roots
bash backend/start_backend.sh
```

`start_backend.sh` and the backend both read it; real environment variables override the file. When
`DB_HOST` or `DATABASE_URL` is set the bundled Postgres is not started. Tables are created automatically
on first start.

### Restoring the handover dump on PostgreSQL 18

```bash
psql -U postgres -h 127.0.0.1 <<'SQL'
CREATE ROLE translator_app LOGIN PASSWORD 'CHANGE_ME';
CREATE DATABASE translator OWNER translator_app ENCODING 'UTF8';
SQL
psql -U translator_app -h 127.0.0.1 -d translator -v ON_ERROR_STOP=1 -f translator.sql
# if a "\restrict" line errors:  sed -i '/^\\restrict\|^\\unrestrict/d' translator.sql
mkdir -p /data/translator && tar -xzf translator_storage.tgz -C /data/translator   # then set STORAGE_ROOT
```

Verify checksums first with `sha256sum -c SHA256SUMS`. Note: sessions are not in the dump, so everyone signs in again.
