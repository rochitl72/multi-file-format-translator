import importlib

import pytest
from sqlalchemy.engine import make_url

from server import config


def test_parse_basic():
    text = '# c\nDB_HOST=10.0.0.5\nexport DB_PORT=5433\nDB_PASSWORD="p@ss word"\nEMPTY=\n'
    d = config.parse(text)
    assert d["DB_HOST"] == "10.0.0.5"
    assert d["DB_PORT"] == "5433"
    assert d["DB_PASSWORD"] == "p@ss word"


def test_load_does_not_override_env(tmp_path, monkeypatch):
    f = tmp_path / "c.env"
    f.write_text("DB_HOST=fromfile\nDB_NAME=fromfile\n")
    monkeypatch.setenv("BHASHINI_DBCONFIG", str(f))
    monkeypatch.setenv("DB_HOST", "fromenv")
    monkeypatch.delenv("DB_NAME", raising=False)
    config.load()
    import os
    assert os.environ["DB_HOST"] == "fromenv"
    assert os.environ["DB_NAME"] == "fromfile"


def test_database_url_from_parts(monkeypatch):
    from server import db
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "db.example")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "translator")
    monkeypatch.setenv("DB_USER", "app")
    monkeypatch.setenv("DB_PASSWORD", "p@ss/w:rd#1")
    u = make_url(db.database_url())
    assert u.host == "db.example" and u.database == "translator"
    assert u.username == "app" and u.password == "p@ss/w:rd#1"


def test_split_roots(tmp_path, monkeypatch):
    from server import storage
    i, o, l = tmp_path / "in", tmp_path / "out", tmp_path / "log"
    for n, v in (("INPUT_ROOT", i), ("OUTPUT_ROOT", o), ("LOG_ROOT", l)):
        monkeypatch.setattr(storage, n, v)
    p = storage.resolve("users/alice-abcd1234/2) output/x.txt")
    assert str(p).startswith(str(o))
    p = storage.resolve("users/alice-abcd1234/1) input/x.txt")
    assert str(p).startswith(str(i))
    with pytest.raises(Exception):
        storage.resolve("users/alice-abcd1234/1) input/../../../../etc/passwd")
