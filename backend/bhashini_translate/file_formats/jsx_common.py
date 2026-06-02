"""Shared JSX/TSX/JS/TS source handling — see `jsx.py`, `tsx.py`, `javascript.py`, `typescript.py`."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..paths import TOOLS_JSX_EXTRACTOR
from .base import BaseHandler


def _ensure_node():
    if shutil.which("node") is None:
        raise RuntimeError(
            "JSX/TSX support needs Node.js + @babel/parser.\n"
            "Run:  cd tools && npm install"
        )


class JsxSourceHandler(BaseHandler):
    """Translate JSXText and whitelisted string-literal props (Babel AST via Node)."""

    name = "jsx"

    def extract(self, path: str, **opts):
        _ensure_node()
        result = subprocess.run(
            ["node", str(TOOLS_JSX_EXTRACTOR), path],
            check=True,
            capture_output=True,
            text=True,
        )
        spans = json.loads(result.stdout)
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()

        # For JSXText nodes the Babel AST value includes all surrounding
        # whitespace (newlines + indent spaces).  The translator should only
        # see the stripped text; rebuild() re-wraps it with the original
        # leading/trailing whitespace from the source character offsets.
        # StringLiteral values are already clean (no surrounding whitespace).
        segments = [
            s["value"].strip() if s["kind"] == "JSXText" else s["value"]
            for s in spans
        ]
        return segments, (source, spans)

    def rebuild(self, translated, context):
        source, spans = context
        out = source
        pairs = sorted(
            zip(spans, translated),
            key=lambda p: p[0]["start"],
            reverse=True,
        )
        for span, tr in pairs:
            kind = span["kind"]
            if kind == "JSXText":
                original = source[span["start"] : span["end"]]
                lead = original[: len(original) - len(original.lstrip())]
                trail = original[len(original.rstrip()) :]
                replacement = f"{lead}{tr}{trail}"
            else:
                replacement = json.dumps(tr, ensure_ascii=False)
            out = out[: span["start"]] + replacement + out[span["end"] :]
        return out


class JsxFileHandler(JsxSourceHandler):
    extensions = (".jsx",)


class TsxFileHandler(JsxSourceHandler):
    extensions = (".tsx",)


class JavascriptWithJsxHandler(JsxSourceHandler):
    extensions = (".js",)


class TypescriptWithJsxHandler(JsxSourceHandler):
    extensions = (".ts",)
