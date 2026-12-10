"""Shared delimiter-separated tabular logic for CSV and TSV."""

from __future__ import annotations

import csv
import io
import re
from typing import ClassVar, Iterable

from .base import BaseHandler

_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?$")
# A link is a link even when it contains spaces or non-Latin characters in the file name.
_URL_RE = re.compile(r"^(https?://|ftp://|www\.)", re.I)
# A file-system path ("output_txt\\Folder\\file.txt", "/data/in/file.mp4").
_PATH_RE = re.compile(r"^(?:[A-Za-z]:)?[^\n]*[\\/][^\n]*\.[A-Za-z0-9]{1,5}$")
# Column names that hold identifiers, links or paths are never translated.
_SKIP_HEADER_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:url|urls|uri|link|links|href|path|paths|file|filename|uuid|guid|slug|email|e-mail)(?:$|[^a-z0-9])"
    r"|^id$|_id$|^sku$",
    re.I,
)
_WORDS_RE = re.compile(r"^[^\W\d_]+(?:[ -][^\W\d_]+)?$")
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9_\-#./]{2,}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_BOOL = {"true", "false", "yes", "no", "y", "n", "0", "1"}


def _is_label(cell: str) -> bool:
    """A short plain-word value such as ``Yes``, ``No`` or ``SUCCESS`` (a categorical label)."""
    s = cell.strip()
    return len(s) >= 2 and bool(_WORDS_RE.match(s))


def _looks_like_text(cell: str) -> bool:
    s = cell.strip()
    if not s:
        return False
    if (
        _NUM_RE.match(s)
        or _DATE_RE.match(s)
        or _URL_RE.match(s)
        or _PATH_RE.match(s)
        or _EMAIL_RE.match(s)
        or _UUID_RE.match(s)
    ):
        return False
    if s.lower() in _BOOL:
        return False
    if " " not in s and any(ch.isdigit() for ch in s) and _ID_RE.match(s):
        return False
    if " " in s:
        return True
    return bool(re.search(r"[A-Za-zऀ-ૹଁ-௿ఀ-ೲഀ-ൿกຯ-ໝऀ-෿]{3,}", s))


def is_skipped_header(name: str) -> bool:
    """Columns that hold links, paths or identifiers (``Video_link``, ``id`` ...) are left as they are."""
    return bool(_SKIP_HEADER_RE.search((name or "").strip()))


def detect_text_columns(rows: list[list[str]], header: list[str]) -> list[int]:
    """Pick the columns to translate.

    Every row is looked at, and the share is taken over the *filled* cells only, so a column
    that is empty for most rows (an ``explanation`` filled for 10 of 900 rows) is still found.
    Links, paths and identifier columns are never picked. Columns that hold only short labels
    (``Yes`` / ``No``, ``SUCCESS``) are translated too.
    """
    cols = []
    for ci, name in enumerate(header):
        if is_skipped_header(name):
            continue
        cells = [r[ci] for r in rows if ci < len(r) and r[ci].strip()]
        if not cells:
            continue
        if sum(1 for c in cells if _URL_RE.match(c.strip()) or _PATH_RE.match(c.strip())) * 2 > len(cells):
            continue  # mostly links / paths
        text_hits = sum(1 for c in cells if _looks_like_text(c))
        label_hits = sum(1 for c in cells if _is_label(c))
        if text_hits and text_hits * 4 >= len(cells):
            cols.append(ci)
        elif label_hits == len(cells):
            cols.append(ci)  # every filled cell is a short word label: Yes/No, SUCCESS ...
    return cols


class TabularHandler(BaseHandler):
    """Translate auto-detected or `--columns` text cells in delimiter-separated files."""

    delimiter: ClassVar[str]
    name = "tabular"

    def extract(
        self,
        path: str,
        columns: Iterable[str] | None = None,
        skip_columns: Iterable[str] | None = None,
        **opts,
    ):
        delim = self.delimiter
        with open(path, "r", encoding="utf-8", newline="") as f:
            reader = csv.reader(f, delimiter=delim)
            all_rows = list(reader)
        if not all_rows:
            return [], ([], [], delim, [])
        header, rows = all_rows[0], all_rows[1:]

        if columns:
            requested = set(columns)
            target_cols = [i for i, h in enumerate(header) if h in requested]
            if not target_cols:
                raise ValueError(f"None of {sorted(requested)} found in header {header}")
        else:
            target_cols = detect_text_columns(rows, header)
        if skip_columns:
            skip = {h.strip().lower() for h in skip_columns}
            target_cols = [i for i in target_cols if header[i].strip().lower() not in skip]

        # Identical cells ("No", "SUCCESS", repeated headings) are translated once and reused.
        segments: list[str] = []
        index: dict[str, int] = {}
        plan: list[tuple[int, int, int]] = []
        for ri, row in enumerate(rows):
            for ci in target_cols:
                if ci < len(row) and row[ci].strip():
                    text = row[ci]
                    si = index.get(text)
                    if si is None:
                        si = index[text] = len(segments)
                        segments.append(text)
                    plan.append((ri, ci, si))
        return segments, (header, rows, delim, plan)

    def rebuild(self, translated, context):
        header, rows, delim, plan = context
        for ri, ci, si in plan:
            rows[ri][ci] = translated[si]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delim, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
        return buf.getvalue()
