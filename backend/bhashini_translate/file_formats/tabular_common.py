"""Shared delimiter-separated tabular logic for CSV and TSV."""

from __future__ import annotations

import csv
import io
import re
from typing import ClassVar, Iterable

from .base import BaseHandler

_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?$")
_URL_RE = re.compile(r"^(https?://|www\.)\S+$", re.I)
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9_\-#./]{2,}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_BOOL = {"true", "false", "yes", "no", "y", "n", "0", "1"}


def _looks_like_text(cell: str) -> bool:
    s = cell.strip()
    if not s:
        return False
    if (
        _NUM_RE.match(s)
        or _DATE_RE.match(s)
        or _URL_RE.match(s)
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


def detect_text_columns(rows: list[list[str]], header: list[str]) -> list[int]:
    cols = []
    for ci in range(len(header)):
        sample = [r[ci] for r in rows[:50] if ci < len(r)]
        text_hits = sum(1 for c in sample if _looks_like_text(c))
        if text_hits >= max(1, len(sample) // 4):
            cols.append(ci)
    return cols


class TabularHandler(BaseHandler):
    """Translate auto-detected or `--columns` text cells in delimiter-separated files."""

    delimiter: ClassVar[str]
    name = "tabular"

    def extract(self, path: str, columns: Iterable[str] | None = None, **opts):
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

        segments: list[str] = []
        plan: list[tuple[int, int]] = []
        for ri, row in enumerate(rows):
            for ci in target_cols:
                if ci < len(row) and row[ci].strip():
                    plan.append((ri, ci))
                    segments.append(row[ci])
        return segments, (header, rows, delim, plan)

    def rebuild(self, translated, context):
        header, rows, delim, plan = context
        for (ri, ci), tr in zip(plan, translated):
            rows[ri][ci] = tr
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delim, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
        return buf.getvalue()
