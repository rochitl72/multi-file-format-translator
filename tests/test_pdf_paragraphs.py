import fitz
import pytest

from bhashini_translate.pdf import inplace

PARA = (
    "The quick brown fox jumps over the lazy dog while the sun sets slowly behind "
    "the distant hills and the evening air grows quiet and cool over the valley below."
)


def _make(tmp_path):
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_textbox(fitz.Rect(72, 100, 300, 220), PARA, fontsize=11, fontname="helv")
    pg.insert_text((72, 72), "A Short Heading", fontsize=18, fontname="helv")
    pg.insert_textbox(fitz.Rect(72, 260, 300, 330), PARA, fontsize=11, fontname="helv")
    p = tmp_path / "p.pdf"
    doc.save(p)
    return str(p)


def test_paragraph_mode_merges_wrapped_lines(tmp_path):
    path = _make(tmp_path)
    lines, _ = inplace.extract(path, paragraphs=False)
    paras, ctx = inplace.extract(path, paragraphs=True)
    assert len(paras) < len(lines)
    assert len(paras) == 3  # heading + 2 paragraphs
    body = [t for t in paras if t.startswith("The quick")]
    assert len(body) == 2 and body[0] == PARA  # re-joined with single spaces
    assert max(e["n_lines"] for e in ctx["plan"]) >= 3


def test_heading_not_merged_into_body(tmp_path):
    paras, _ = inplace.extract(_make(tmp_path), paragraphs=True)
    assert "A Short Heading" in paras


def test_rebuild_replaces_text_in_paragraph_mode(tmp_path):
    path = _make(tmp_path)
    segs, ctx = inplace.extract(path, paragraphs=True)
    ctx["target_lang"] = "en"
    out = inplace.rebuild([s.replace("quick brown fox", "SLOW GREEN TURTLE") for s in segs], ctx)
    text = fitz.open(stream=out, filetype="pdf")[0].get_text()
    assert "SLOW GREEN TURTLE" in text and "quick brown" not in text


def test_rebuild_indic_paragraph(tmp_path):
    path = _make(tmp_path)
    segs, ctx = inplace.extract(path, paragraphs=True)
    ctx["target_lang"] = "hi"
    out = inplace.rebuild(["नमस्ते दुनिया " * 12 if len(s) > 60 else "नमस्ते" for s in segs], ctx)
    assert fitz.open(stream=out, filetype="pdf")[0].get_text().strip()


def test_env_switch(monkeypatch):
    monkeypatch.setenv("BHASHINI_PDF_PARAGRAPHS", "0")
    assert inplace.paragraphs_enabled() is False
    assert inplace.paragraphs_enabled({"paragraphs": True}) is True
    monkeypatch.delenv("BHASHINI_PDF_PARAGRAPHS")
    assert inplace.paragraphs_enabled() is True
