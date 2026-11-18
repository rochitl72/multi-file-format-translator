"""The API process can serve the built frontend without shadowing /api."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.server.spa import mount_frontend


def _app(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<html>SPA</html>")
    (tmp_path / "favicon.txt").write_text("fav")
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    assert mount_frontend(app, tmp_path) is True
    return TestClient(app)


def test_api_assets_routes_and_files(tmp_path):
    c = _app(tmp_path)
    assert c.get("/api/ping").json() == {"ok": True}
    assert c.get("/api/unknown").status_code == 404  # never falls through to index.html
    assert c.get("/assets/app.js").text == "console.log(1)"
    assert "SPA" in c.get("/").text
    assert "SPA" in c.get("/login").text  # client-side route
    assert c.get("/favicon.txt").text == "fav"


def test_cannot_escape_the_build_folder(tmp_path):
    secret = tmp_path.parent / "secret.txt"
    secret.write_text("nope")
    c = _app(tmp_path)
    r = c.get("/..%2fsecret.txt")
    assert "nope" not in r.text


def test_no_build_means_no_mount(tmp_path):
    assert mount_frontend(FastAPI(), tmp_path) is False
