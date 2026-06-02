"""LaTeX (.tex) handler - translate human-readable content, preserve markup.

Goals:
- Translate natural language text in a .tex file.
- Never translate LaTeX commands, environment markers, math regions, comments,
  or code-like verbatim/listing blocks.
- Preserve sensitive literals (emails, phone numbers) verbatim even when they
  appear in translatable text.

This is a lightweight heuristic parser (not a full TeX engine). It aims to be
safe: when uncertain, we skip rather than risk corrupting LaTeX syntax.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .base import BaseHandler, register


# Environments whose contents should never be translated.
_SKIP_ENVS = {
    "verbatim",
    "Verbatim",
    "lstlisting",
    "minted",
    "comment",
}

# Math-like environments to skip entirely.
_MATH_ENVS = {
    "equation",
    "equation*",
    "align",
    "align*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
    "math",
    "displaymath",
}

_BEGIN_RE = re.compile(r"\\begin\{([^\}]+)\}")
_END_RE = re.compile(r"\\end\{([^\}]+)\}")

# Sensitive patterns to preserve verbatim.
_EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)
# Intentionally conservative phone matcher: needs >= 8 digits overall.
_PHONE_RE = re.compile(
    r"(?:(?<!\w)(?:\+?\d{1,3}[\s\-\.]?)?(?:\(?\d{2,5}\)?[\s\-\.]?)?)"
    r"(?:\d[\s\-\.]?){7,}\d(?!\w)"
)


def _looks_translatable(s: str) -> bool:
    # Must contain at least one letter; skip pure numbers/punctuation.
    return any(ch.isalpha() for ch in s)

_SENSITIVE_RE = re.compile(
    f"(?:{_EMAIL_RE.pattern})|(?:{_PHONE_RE.pattern})",
    re.IGNORECASE,
)

# LaTeX length units that should never be translated (e.g., 1pt, 0.5em).
_LATEX_MEASURE_RE = re.compile(
    r"^\s*[+\-]?\d+(?:\.\d+)?\s*(?:pt|mm|cm|in|em|ex|bp|pc|dd|cc|sp)\s*$",
    re.IGNORECASE,
)

_BEGIN_DOC_RE = re.compile(r"\\begin\{document\}")
_DOCCLASS_RE = re.compile(r"^\s*\\documentclass(?:\[[^\]]*\])?\{[^\}]+\}\s*$", re.MULTILINE)

# Basic check for Indic scripts (covers Tamil and most common Indian scripts).
_INDIC_CHAR_RE = re.compile(r"[\u0900-\u0D7F]")


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    value: str


class TexHandler(BaseHandler):
    extensions = (".tex",)
    name = "tex"

    def extract(self, path: str, **opts):
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()

        spans: list[_Span] = []
        segments: list[str] = []

        i = 0
        n = len(src)
        env_stack: list[str] = []
        in_math = False
        math_delim = ""  # "$", "$$", r"\(", r"\["
        translate_enabled = False  # start translating only after \begin{document}

        # Commands where certain brace groups must never be translated.
        # - \href{URL}{VISIBLE_TEXT}: skip first group (URL), translate second
        # - \url{URL}: skip the only group
        # - \includegraphics{path}: skip
        _skip_first_group_for = {"href"}
        _skip_all_groups_for = {"url", "includegraphics", "input", "include"}
        pending_skip_groups = 0

        buf_start: int | None = None

        def flush_buf(until: int):
            nonlocal buf_start
            if buf_start is None:
                return
            raw = src[buf_start:until]
            abs_start = buf_start
            buf_start = None
            if not raw.strip():
                return

            def should_translate_chunk(chunk: str) -> bool:
                c = chunk.strip()
                if not c:
                    return False
                if not _looks_translatable(c):
                    return False
                # Protect LaTeX dimensions and similar tiny tokens.
                if _LATEX_MEASURE_RE.match(c):
                    return False
                # Single-token short strings are often non-natural text.
                if " " not in c and len(c) <= 3:
                    return False
                return True

            # Split around emails/phones so they are preserved byte-for-byte.
            last = 0
            for m in _SENSITIVE_RE.finditer(raw):
                gap = raw[last : m.start()]
                if should_translate_chunk(gap):
                    spans.append(
                        _Span(
                            start=abs_start + last,
                            end=abs_start + m.start(),
                            value=gap,
                        )
                    )
                    segments.append(gap.strip())
                last = m.end()
            tail = raw[last:]
            if should_translate_chunk(tail):
                spans.append(
                    _Span(
                        start=abs_start + last,
                        end=abs_start + len(raw),
                        value=tail,
                    )
                )
                segments.append(tail.strip())

        def start_buf(at: int):
            nonlocal buf_start
            if buf_start is None:
                buf_start = at

        def current_env_skipped() -> bool:
            return any(e in _SKIP_ENVS or e in _MATH_ENVS for e in env_stack)

        while i < n:
            ch = src[i]

            # Before \begin{document}, do not translate anything at all.
            # This prevents breaking \documentclass, \usepackage, etc.
            if not translate_enabled:
                m_begin_doc = _BEGIN_RE.match(src, i) if ch == "\\" else None
                if m_begin_doc and m_begin_doc.group(1) == "document":
                    translate_enabled = True
                    i = m_begin_doc.end()
                    continue
                i += 1
                continue

            # If inside a skipped environment, fast-forward to its \end{...}.
            if env_stack and current_env_skipped():
                m_end = _END_RE.search(src, i)
                if not m_end:
                    break
                env = m_end.group(1)
                # Only pop if it's the current top; otherwise jump to match and continue scanning.
                if env_stack and env_stack[-1] == env:
                    i = m_end.end()
                    env_stack.pop()
                    continue
                i = m_end.end()
                continue

            # Math mode handling (skip contents)
            if in_math:
                if math_delim == "$$" and src.startswith("$$", i):
                    in_math = False
                    i += 2
                    continue
                if math_delim == "$" and ch == "$":
                    in_math = False
                    i += 1
                    continue
                if math_delim == r"\(" and src.startswith(r"\)", i):
                    in_math = False
                    i += 2
                    continue
                if math_delim == r"\[" and src.startswith(r"\]", i):
                    in_math = False
                    i += 2
                    continue
                i += 1
                continue

            # Comments: % to end of line (unless escaped as \%)
            if ch == "%" and (i == 0 or src[i - 1] != "\\"):
                flush_buf(i)
                nl = src.find("\n", i)
                if nl == -1:
                    break
                i = nl + 1
                continue

            # Environment begin/end
            if ch == "\\":
                # Flush any accumulated plain text before commands.
                flush_buf(i)

                # \begin{...}
                m_begin = _BEGIN_RE.match(src, i)
                if m_begin:
                    env_stack.append(m_begin.group(1))
                    i = m_begin.end()
                    continue

                # \end{...}
                m_end = _END_RE.match(src, i)
                if m_end:
                    env = m_end.group(1)
                    if env_stack and env_stack[-1] == env:
                        env_stack.pop()
                    i = m_end.end()
                    continue

                # Inline/display math delimiters \(...\) and \[...\]
                if src.startswith(r"\(", i):
                    in_math = True
                    math_delim = r"\("
                    i += 2
                    continue
                if src.startswith(r"\[", i):
                    in_math = True
                    math_delim = r"\["
                    i += 2
                    continue

                # Skip command token: \foo or \%
                j = i + 1
                cmd = ""
                if j < n and src[j].isalpha():
                    k = j
                    while k < n and src[k].isalpha():
                        k += 1
                    cmd = src[j:k]
                    j = k
                elif j < n:
                    j += 1  # single-char command like \%, \_, \&

                # Set up brace-group skipping for URL/path-like arguments.
                if cmd.lower() in _skip_first_group_for:
                    pending_skip_groups = max(pending_skip_groups, 1)
                elif cmd.lower() in _skip_all_groups_for:
                    # Skip the next immediate group if present. (Most of these have one group.)
                    pending_skip_groups = max(pending_skip_groups, 1)

                i = j
                continue

            # Dollar math $...$ / $$...$$
            if ch == "$":
                flush_buf(i)
                if src.startswith("$$", i):
                    in_math = True
                    math_delim = "$$"
                    i += 2
                else:
                    in_math = True
                    math_delim = "$"
                    i += 1
                continue

            # If a command requested skipping the next {...} group(s), do it here.
            if pending_skip_groups > 0 and ch == "{":
                flush_buf(i)
                depth = 1
                i += 1
                while i < n and depth > 0:
                    c = src[i]
                    if c == "\\":
                        # Skip escaped chars like \{ \} \\ etc.
                        i += 2
                        continue
                    if c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                    i += 1
                pending_skip_groups -= 1
                continue

            # Preserve brace structure exactly; never include braces in model input.
            if ch in "{}":
                flush_buf(i)
                i += 1
                continue

            # Preserve option blocks exactly; these often contain LaTeX keys like
            # [leftmargin=0in,label={}] that must never be translated.
            if ch == "[":
                flush_buf(i)
                depth = 1
                i += 1
                while i < n and depth > 0:
                    c = src[i]
                    if c == "\\":
                        # Skip escaped chars to avoid accidental delimiter handling.
                        i += 2
                        continue
                    if c == "[":
                        depth += 1
                    elif c == "]":
                        depth -= 1
                    i += 1
                continue

            # Normal text
            start_buf(i)
            i += 1

        flush_buf(n)
        return segments, (src, spans)

    def rebuild(self, translated, context):
        src, spans = context
        out = src

        # Replace from highest offset to lowest so indices stay valid.
        pairs = sorted(zip(spans, translated), key=lambda p: p[0].start, reverse=True)
        for span, tr in pairs:
            original = src[span.start : span.end]
            lead = original[: len(original) - len(original.lstrip())]
            trail = original[len(original.rstrip()) :]
            replacement = f"{lead}{tr}{trail}"
            out = out[: span.start] + replacement + out[span.end :]
        return self._ensure_unicode_latex_preamble(out)

    def _ensure_unicode_latex_preamble(self, tex: str) -> str:
        """Auto-fix preamble for translated Indic Unicode output.

        This keeps output compile-friendly on Overleaf by injecting XeLaTeX/LuaLaTeX
        font config and disabling common conflicting legacy font packages.
        """
        if not _INDIC_CHAR_RE.search(tex):
            return tex

        m_begin = _BEGIN_DOC_RE.search(tex)
        if not m_begin:
            return tex

        pre = tex[: m_begin.start()]
        post = tex[m_begin.start() :]

        # If we've already injected a stable Unicode block, leave as-is.
        if "% --- auto-injected unicode font block ---" in pre:
            return tex

        lines = pre.splitlines()
        patched: list[str] = []
        for line in lines:
            raw = line.strip()
            if (
                raw.startswith("\\usepackage[T1]{fontenc}")
                or raw.startswith("\\usepackage{tgheros}")
                or raw.startswith("\\usepackage[scale=0.90,lf]{FiraMono}")
                or raw.startswith("\\renewcommand*\\familydefault{\\sfdefault}")
                or raw.startswith("\\usepackage[english]{babel}")
                or raw.startswith("\\usepackage{polyglossia}")
                or raw.startswith("\\setmainlanguage{")
                or raw.startswith("\\setotherlanguage{")
                or raw.startswith("\\usepackage{ucharclasses}")
                or raw.startswith("\\setTransitionsForTamil")
            ):
                patched.append(f"% auto-disabled for Unicode Indic: {line}")
            else:
                patched.append(line)

        pre2 = "\n".join(patched)
        if lines:
            pre2 += "\n"

        unicode_block = (
            "% --- auto-injected unicode font block ---\n"
            "\\usepackage{fontspec}\n"
            "% Use a Unicode font that supports Tamil glyphs.\n"
            "\\setmainfont{Noto Serif Tamil}\n"
            "\\setlength{\\footskip}{5pt}\n"
            "% --- end auto-injected unicode font block ---\n"
        )

        # Insert after \documentclass if available, otherwise at end of preamble.
        m_doc = _DOCCLASS_RE.search(pre2)
        if m_doc:
            insert_at = m_doc.end()
            pre2 = pre2[:insert_at] + "\n" + unicode_block + pre2[insert_at:]
        else:
            pre2 = pre2 + "\n" + unicode_block

        return pre2 + post


register(TexHandler())

