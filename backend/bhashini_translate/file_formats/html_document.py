"""Shared HTML DOM extraction/rebuild for `.html`, `.htm`, `.xhtml`.

Translated:
  * Text nodes anywhere in <body> or detached, EXCEPT inside the SKIP_TAGS set.
  * Attribute values listed in TRANSLATABLE_ATTRS (alt, title, placeholder,
    aria-label, aria-placeholder, value of <input type=submit/button>).
  * <meta name="description"|"keywords"> content.
  * <title> text.

Never translated:
  * <script>, <style>, <code>, <pre>, <kbd>, <samp>, <var>, <noscript>
  * Tag names, attribute names, attribute values not in the whitelist
  * HTML comments
"""

from __future__ import annotations

from .base import BaseHandler

SKIP_TAGS = {"script", "style", "code", "pre", "kbd", "samp", "var", "noscript", "template"}

TRANSLATABLE_ATTRS = (
    "alt",
    "title",
    "placeholder",
    "aria-label",
    "aria-placeholder",
    "aria-description",
    "aria-roledescription",
    "summary",
)

_INPUT_VALUE_TYPES = {"button", "submit", "reset"}


class HtmlMarkupHandler(BaseHandler):
    """Subclass with a single extension — registration happens in `html.py`, `htm.py`, `xhtml.py`."""

    name = "html"

    def extract(self, path: str, **opts):
        from bs4 import BeautifulSoup, NavigableString, Comment, Doctype, CData, ProcessingInstruction

        with open(path, "r", encoding="utf-8") as f:
            soup = BeautifulSoup(f.read(), "lxml")

        segments: list[str] = []
        plan: list[tuple[str, object, object]] = []

        _SKIP_NODE_TYPES = (Comment, Doctype, CData, ProcessingInstruction)

        for node in soup.find_all(string=True):
            if isinstance(node, _SKIP_NODE_TYPES):
                continue
            parent_chain = {p.name for p in node.parents if getattr(p, "name", None)}
            if parent_chain & SKIP_TAGS:
                continue
            text = str(node)
            if not text.strip():
                continue
            segments.append(text)
            plan.append(("text", node, None))

        for tag in soup.find_all(True):
            for attr in TRANSLATABLE_ATTRS:
                if attr in tag.attrs:
                    val = tag.attrs[attr]
                    if isinstance(val, list):
                        val = " ".join(val)
                    if val and val.strip():
                        segments.append(val)
                        plan.append(("attr", tag, attr))
            if tag.name == "input":
                t = (tag.get("type") or "").lower()
                if t in _INPUT_VALUE_TYPES and tag.get("value", "").strip():
                    segments.append(tag["value"])
                    plan.append(("attr", tag, "value"))
            if tag.name == "meta":
                name = (tag.get("name") or "").lower()
                if name in {"description", "keywords"} and tag.get("content", "").strip():
                    segments.append(tag["content"])
                    plan.append(("attr", tag, "content"))

        return segments, (soup, plan)

    def rebuild(self, translated, context):
        from bs4 import NavigableString

        soup, plan = context
        for (kind, holder, key), tr in zip(plan, translated):
            if kind == "text":
                original = str(holder)
                lead = original[: len(original) - len(original.lstrip())]
                trail = original[len(original.rstrip()) :]
                holder.replace_with(NavigableString(f"{lead}{tr}{trail}"))
            elif kind == "attr":
                holder[key] = tr
        return str(soup)


class HtmlFileHandler(HtmlMarkupHandler):
    extensions = (".html",)


class HtmFileHandler(HtmlMarkupHandler):
    extensions = (".htm",)


class XhtmlFileHandler(HtmlMarkupHandler):
    extensions = (".xhtml",)
