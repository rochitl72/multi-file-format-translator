"""Tab-separated values (`.tsv`)."""

from __future__ import annotations

from .base import register
from .tabular_common import TabularHandler


class TsvHandler(TabularHandler):
    extensions = (".tsv",)
    delimiter = "\t"
    name = "tsv"


register(TsvHandler())
