"""Shared line-based extraction for plain text inputs."""

from __future__ import annotations

from .base import BaseHandler


class LineBasedTextHandler(BaseHandler):
    """Translate non-empty lines; preserve leading whitespace and line endings."""

    def extract(self, path: str, **opts):
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines(keepends=True)
        segments: list[str] = []
        plan: list[tuple[int, str]] = []
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped:
                plan.append((i, line))
                segments.append(stripped)
        return segments, (lines, plan)

    def rebuild(self, translated, context):
        lines, plan = context
        out = list(lines)
        for (idx, original), tr in zip(plan, translated):
            leading = original[: len(original) - len(original.lstrip())]
            trailing = original[len(original.rstrip()) :]
            out[idx] = f"{leading}{tr}{trailing}"
        return "".join(out)
