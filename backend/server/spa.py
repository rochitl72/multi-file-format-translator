"""Serve the built frontend (``frontend/dist``) from the API process.

One process, one port: ``/api/*`` stays with FastAPI, every other GET returns a
file from the build or, for client-side routes such as ``/login``, ``index.html``.
Skipped silently when no build exists (development uses the Vite dev server).
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_API_PREFIXES = ("api/", "docs", "redoc", "openapi.json", "health")


def mount_frontend(app: FastAPI, dist: Path) -> bool:
    dist = dist.resolve()
    index = dist / "index.html"
    if not index.is_file():
        return False
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(_API_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        target = (dist / path).resolve()
        if path and target.is_file() and dist in target.parents:
            return FileResponse(target)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True
