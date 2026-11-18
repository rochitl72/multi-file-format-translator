"""Auth, ownership, per-user folders and real progress — no model/GPU needed."""
import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.app as appmod
from backend.server import auth, db, storage
from bhashini_translate import progress


class _FakeTranslator:
    device = "cpu"


def _fake_translate_file(input_path, out_dir, src, targets, translator=None, **kw):
    # Emulates the pipeline's honest progress ticks.
    import logging

    logging.getLogger("bhashini_translate.pipeline").info("fake pipeline stage timing line")
    progress.report("extract", 0, 1)
    progress.report("extract", 1, 1)
    for i in range(1, 5):
        progress.report("translate", i, 4)
    progress.report("rebuild", 0, 1)
    out = Path(out_dir) / targets[0] / Path(input_path).name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("TRANSLATED:" + Path(input_path).read_text(), encoding="utf-8")
    progress.report("rebuild", 1, 1)
    return {targets[0]: str(out)}


@pytest.fixture()
def client(monkeypatch):
    import bhashini_translate.selfcheck as sc

    monkeypatch.setattr(appmod, "_get_translator", lambda: _FakeTranslator())
    monkeypatch.setattr(appmod, "translate_file", _fake_translate_file)
    monkeypatch.setattr(sc, "run_self_check", lambda t: {"ok": True})
    db.reset_engine()
    db.init_db()
    with db.begin() as con:
        for t in (db.jobs, db.sessions, db.audit_log, db.users):
            con.execute(t.delete())
    auth.reset_throttle()
    # The queue binds to the first event loop that uses it; each TestClient has its own.
    monkeypatch.setattr(appmod, "_job_queue", asyncio.Queue())
    with TestClient(appmod.app) as c:
        yield c


def _register(c, email="a@example.com", pw="correct horse battery"):
    uname = "user_" + email.split("@")[0].lower()
    r = c.post("/api/auth/register", json={"username": uname, "email": email, "password": pw, "display_name": "A"})
    assert r.status_code == 200, r.text
    return r.json()


def _wait(c, job_id, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = c.get(f"/api/jobs/{job_id}").json()
        if s["status"] in ("succeeded", "failed"):
            return s
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_endpoints_require_login(client):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs/x").status_code == 401
    assert client.get("/api/jobs/x/download").status_code == 401
    assert client.post("/api/jobs", files={"file": ("a.txt", b"hi")}, data={"to": "ta"}).status_code == 401
    assert client.post("/api/translate/json", json={"to": "ta", "document": {}}).status_code == 401
    assert client.get("/api/health").status_code == 200  # public
    assert client.get("/api/languages").status_code == 200


def test_register_login_logout_and_cookie_flags(client):
    u = _register(client)
    assert u["role"] == "admin"  # first account
    set_cookie = client.cookies.jar
    assert any(c.name == auth.COOKIE_NAME for c in set_cookie)
    assert client.get("/api/auth/me").json()["email"] == "a@example.com"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    bad = client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong-password"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "A@Example.com", "password": "correct horse battery"})
    assert ok.status_code == 200
    raw = ok.headers["set-cookie"].lower()
    assert "httponly" in raw and "samesite=lax" in raw


def test_password_rules_and_duplicates(client):
    r = client.post("/api/auth/register", json={"username": "user_b", "email": "b@example.com", "password": "short"})
    assert r.status_code == 400
    _register(client)
    r = client.post("/api/auth/register", json={"username": "someone_else", "email": "A@example.com", "password": "another long password"})
    assert r.status_code == 400


def test_login_lockout(client):
    _register(client)
    client.post("/api/auth/logout")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "nope-nope-nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct horse battery"})
    assert r.status_code == 429


def test_user_folders_provisioned(client):
    u = _register(client)
    root = storage.user_root(u["id"])
    assert (root / "1) input").is_dir()
    assert (root / "2) output").is_dir()
    assert (root / "3) log").is_dir()


def test_job_lifecycle_files_progress_and_logs(client):
    u = _register(client)
    r = client.post("/api/jobs", files={"file": ("note.txt", b"hello")}, data={"to": "ta", "src": "en"})
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    s = _wait(client, job_id)
    assert s["status"] == "succeeded", s
    assert s["progress_pct"] == 100.0
    assert "/" not in (s["out_path"] or "")  # no server paths leak
    d = client.get(f"/api/jobs/{job_id}/download")
    assert d.status_code == 200 and d.text == "TRANSLATED:hello"

    root = storage.user_root(u["id"])
    assert list((root / "1) input").glob(f"{job_id}*"))
    assert (root / "2) output" / job_id / "ta" / f"{job_id}.txt").exists()
    job_log = root / "3) log" / f"{job_id}.log"
    assert job_log.exists() and "fake pipeline stage timing line" in job_log.read_text()  # not empty
    line = (root / "3) log" / "execution_log.jsonl").read_text().strip().splitlines()[-1]
    assert job_id in line and '"succeeded"' in line

    with db.begin() as con:
        ev = [r[0] for r in con.execute(db.audit_log.select().with_only_columns(db.audit_log.c.event))]
    assert {"user.created", "auth.login", "job.created", "job.succeeded"} <= set(ev)


def test_other_users_cannot_see_or_download(client):
    _register(client, "a@example.com")
    job_id = client.post("/api/jobs", files={"file": ("n.txt", b"secret")}, data={"to": "ta"}).json()["job_id"]
    _wait(client, job_id)
    client.post("/api/auth/logout")

    _register(client, "b@example.com")
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    assert client.get(f"/api/jobs/{job_id}/download").status_code == 404
    assert client.get("/api/jobs").json()["jobs"] == []
    assert client.get("/api/admin/audit").status_code == 404  # non-admin


def test_admin_audit_visible_to_admin(client):
    _register(client)
    r = client.get("/api/admin/audit")
    assert r.status_code == 200 and r.json()["events"]


def test_storage_resolve_blocks_escape():
    with pytest.raises(ValueError):
        storage.resolve("../../etc/passwd")
    with pytest.raises(ValueError):
        storage.resolve("/etc/passwd")


def test_progress_percent_is_monotonic_across_stages():
    seq = [
        progress.percent("extract", 0, 1), progress.percent("extract", 1, 1),
        progress.percent("translate", 0, 10), progress.percent("translate", 5, 10),
        progress.percent("translate", 10, 10),
        progress.percent("rebuild", 0, 1), progress.percent("rebuild", 1, 1),
        progress.percent("done", 1, 1),
    ]
    assert seq == sorted(seq) and seq[-1] == 100.0


def test_closed_registration(client, monkeypatch):
    monkeypatch.setenv("BHASHINI_ALLOW_REGISTRATION", "0")
    r = client.post("/api/auth/register", json={"username": "zed", "email": "z@example.com", "password": "long enough password"})
    assert r.status_code == 403


def test_postgres_ddl_compiles():
    """No Postgres here, but make sure the schema is valid for that dialect."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    for t in db.metadata.sorted_tables:
        ddl = str(CreateTable(t).compile(dialect=postgresql.dialect()))
        assert t.name in ddl
        for ix in t.indexes:
            str(CreateIndex(ix).compile(dialect=postgresql.dialect()))
    assert "BIGSERIAL" in str(CreateTable(db.audit_log).compile(dialect=postgresql.dialect()))


def test_database_url_normalisation(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h:5432/d")
    assert db.database_url() == "postgresql+psycopg://u:p@h:5432/d"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/d")
    assert db.database_url().startswith("postgresql+psycopg://")


def test_translator_reports_real_progress():
    """_translate_many must tick once per model input, not on a timer."""
    from bhashini_translate.translator import Translator

    class _R:
        def __init__(self, t):
            self.hypotheses = [[t]]

    class _CT2:
        def translate_iterable(self, inputs, **kw):
            for i in inputs:
                yield _R("x")

    class _SP:
        def decode(self, toks):
            return "".join(toks)

    t = Translator.__new__(Translator)
    t._sp, t._ct2, t.beam_size = _SP(), _CT2(), 1
    t._ensure_loaded = lambda: None
    import bhashini_translate.translator as tm

    tm.split_into_sentence_chunks = lambda text: [text]
    tm.get_model_inputs = lambda chunk, sl, tl, sp: [[chunk]]
    tm.onemt_lang_key = lambda iso: iso
    seen = []
    with progress.listen(lambda stage, d, n: seen.append((stage, d, n))):
        out = t._translate_many(["a", "b", "c"], "en", "ta")
    assert out == ["x", "x", "x"]
    assert seen == [("translate", 0, 3), ("translate", 1, 3), ("translate", 2, 3), ("translate", 3, 3)]


def test_folder_is_username_plus_short_id_and_login_by_username(client):
    u = _register(client)
    assert u["username"] == "user_a"
    root = storage.user_root(u["id"])
    assert root.name == f"user_a-{u['id'][:8]}"
    client.post("/api/auth/logout")
    ok = client.post("/api/auth/login", json={"identifier": "User_A", "password": "correct horse battery"})
    assert ok.status_code == 200 and ok.json()["username"] == "user_a"


def test_username_rules(client):
    _register(client)
    bad = ["ab", "has space", "../etc", "x" * 33, ".dot", "UPPER_ok_but_taken"]
    for name in bad[:5]:
        r = client.post("/api/auth/register", json={"username": name, "email": "q@example.com", "password": "long enough password"})
        assert r.status_code in (400, 422), name
    r = client.post("/api/auth/register", json={"username": "USER_A", "email": "q@example.com", "password": "long enough password"})
    assert r.status_code == 400 and "taken" in r.text


def test_migration_renames_legacy_folder_and_job_paths(client):
    u = _register(client)
    job_id = client.post("/api/jobs", files={"file": ("n.txt", b"hi")}, data={"to": "ta"}).json()["job_id"]
    _wait(client, job_id)
    uid = u["id"]
    new_root = storage.user_root(uid)
    legacy = storage.USERS_DIR / uid
    new_root.rename(legacy)  # simulate the old layout
    with db.begin() as con:
        con.execute(db.users.update().values(username=None, folder=None))
        for j in con.execute(db.jobs.select()).mappings().all():
            con.execute(db.jobs.update().where(db.jobs.c.id == j["id"]).values(
                input_path=j["input_path"].replace(new_root.name, uid),
                output_path=(j["output_path"] or "").replace(new_root.name, uid) or None))
    storage._folder_cache.clear()
    assert storage.migrate_user_folders() == 1
    assert storage.migrate_user_folders() == 0  # idempotent
    root = storage.user_root(uid)
    assert root.name.endswith(uid[:8]) and root.is_dir() and not legacy.exists()
    assert client.get(f"/api/jobs/{job_id}/download").text == "TRANSLATED:hi"


def test_job_status_exposes_stage_progress(client):
    _register(client)
    job_id = client.post("/api/jobs", files={"file": ("n.txt", b"hello")}, data={"to": "ta", "src": "en"}).json()["job_id"]
    s = _wait(client, job_id)
    prog = s["progress"]
    keys = [st["key"] for st in prog["stages"]]
    assert keys == ["queued", "analyse", "language", "ocr", "extract", "translate", "rebuild", "save"]
    assert prog["pct"] == 100.0
    by = {st["key"]: st for st in prog["stages"]}
    assert by["queued"]["state"] == "done" and by["translate"]["state"] == "done"
    assert by["ocr"]["state"] == "skipped"  # never needed -> says so
