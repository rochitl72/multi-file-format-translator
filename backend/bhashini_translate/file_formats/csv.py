"""Comma-separated values (`.csv`)."""

from __future__ import annotations

from .base import register
from .tabular_common import TabularHandler


class CsvHandler(TabularHandler):
    extensions = (".csv",)
    delimiter = ","
    name = "csv"


register(CsvHandler())
