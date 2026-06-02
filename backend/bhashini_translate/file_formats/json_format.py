"""JSON (`.json`) — translate human-readable string values; preserve structure."""

from __future__ import annotations

import copy
import json
from typing import Any, Iterable

from .base import BaseHandler, register
from .tabular_common import _looks_like_text


def _walk_strings(
    node: Any,
    path: tuple[str | int, ...],
    segments: list[str],
    paths: list[tuple[str | int, ...]],
) -> None:
    """DFS: collect translatable string leaves with JSON path for rebuild."""
    if isinstance(node, str):
        if _looks_like_text(node):
            segments.append(" ".join(node.split()))
            paths.append(path)
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if not isinstance(k, str):
                continue
            p = path + (k,)
            _walk_strings(v, p, segments, paths)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            p = path + (i,)
            _walk_strings(v, p, segments, paths)


def _walk_filtered_roots(
    root: dict[str, Any],
    top_keys: list[str],
    segments: list[str],
    paths: list[tuple[str | int, ...]],
) -> None:
    """Only recurse under selected top-level object keys (order = ``top_keys``)."""
    for k in top_keys:
        if k not in root:
            continue
        _walk_strings(root[k], (k,), segments, paths)


def _set_at(root: Any, path: tuple[str | int, ...], value: str) -> None:
    cur: Any = root
    for key in path[:-1]:
        cur = cur[key]
    cur[path[-1]] = value


class JsonHandler(BaseHandler):
    """Translate string values in JSON; keys and non-string scalars unchanged.

    Optional ``json_keys``: restrict translation to subtrees under these
    top-level keys (root must be a JSON object). When omitted, every
    translatable string in the tree is collected (same heuristics as CSV).
    """

    extensions = (".json",)
    name = "json"

    def extract(self, path: str, json_keys: Iterable[str] | None = None, **opts):
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
        try:
            root = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in {path!r}: {e}") from e

        segments: list[str] = []
        paths: list[tuple[str | int, ...]] = []

        if json_keys:
            seen: set[str] = set()
            jk: list[str] = []
            for x in json_keys:
                s = str(x).strip()
                if s and s not in seen:
                    seen.add(s)
                    jk.append(s)
            if not isinstance(root, dict):
                raise ValueError(
                    "``json_keys`` filtering requires a JSON object at the root "
                    f"(got {type(root).__name__})."
                )
            _walk_filtered_roots(root, jk, segments, paths)
        else:
            _walk_strings(root, (), segments, paths)

        return segments, {
            "root": copy.deepcopy(root),
            "paths": paths,
            "src_path": path,
        }

    def rebuild(self, translated: list[str], context: dict[str, Any]) -> str:
        root = copy.deepcopy(context["root"])
        paths: list[tuple[str | int, ...]] = context["paths"]
        if len(translated) != len(paths):
            raise ValueError(
                f"JSON rebuild mismatch: {len(translated)} translations "
                f"for {len(paths)} paths"
            )
        for path, text in zip(paths, translated):
            _set_at(root, path, text)
        return json.dumps(root, ensure_ascii=False, indent=2) + "\n"


register(JsonHandler())
