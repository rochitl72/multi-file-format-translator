"""Markdown (`.md`) — line-based translation with code-block awareness.

Translated:
  - Regular paragraph text, headings, list items, blockquotes.

Never translated:
  - Fenced code blocks (``` ... ``` or ~~~ ... ~~~), including the fence lines.
  - Indented code blocks (lines starting with 4 spaces or a tab).
  - Inline code (`...`) is sent as-is; the translator sees it but typically
    leaves code tokens unchanged. We preserve it in the segment as-is.

The rebuild logic is inherited from LineBasedTextHandler and restores the
original line structure verbatim, only replacing the translatable lines.
"""

from __future__ import annotations

from .base import register
from .line_text_common import LineBasedTextHandler


class MarkdownHandler(LineBasedTextHandler):
    extensions = (".md",)
    name = "markdown"

    # Fence patterns (backtick or tilde, 3 or more).
    _FENCE_OPEN = ("```", "~~~")

    def extract(self, path: str, **opts):
        with open(path, "r", encoding="utf-8") as f:
            lines = f.read().splitlines(keepends=True)

        segments: list[str] = []
        plan: list[tuple[int, str]] = []
        in_fence = False
        fence_marker = ""

        for i, line in enumerate(lines):
            stripped = line.strip()

            # Detect fenced code block open/close.
            if not in_fence:
                for marker in self._FENCE_OPEN:
                    if stripped.startswith(marker):
                        in_fence = True
                        fence_marker = marker
                        break  # skip this fence-open line (don't translate)
                if in_fence:
                    continue

                # Indented code block: line starts with 4 spaces or a tab.
                raw_line = line.rstrip("\n\r")
                if raw_line.startswith("    ") or raw_line.startswith("\t"):
                    continue  # skip — indented code block

                # Translate this line if it has visible text content.
                if stripped:
                    plan.append((i, line))
                    segments.append(stripped)
            else:
                # Inside a fenced block: skip until closing fence.
                if stripped.startswith(fence_marker):
                    in_fence = False
                    fence_marker = ""
                # Either way, never translate lines inside a fence.

        return segments, (lines, plan)


register(MarkdownHandler())
