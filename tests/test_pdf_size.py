import fitz

from bhashini_translate.pdf import inplace


def test_many_lines_do_not_bloat_output(tmp_path):
    """Each line used to embed its own copy of the font (471 KB -> 42 MB in the field)."""
    doc = fitz.open()
    for _ in range(3):
        pg = doc.new_page()
        for i in range(60):
            pg.insert_text((50, 40 + i * 12), f"Line number {i} with some ordinary english words", fontsize=9)
    src = tmp_path / "many.pdf"
    doc.save(src)
    segs, ctx = inplace.extract(str(src), paragraphs=False)
    ctx["target_lang"] = "hi"
    out = inplace.rebuild(["यह एक परीक्षण वाक्य है " + s[-6:] for s in segs], ctx)
    d = fitz.open(stream=out, filetype="pdf")
    assert "एक" in d[0].get_text()  # plain (non-conjunct) letters extract fine
    # one shared, subset font: far below the ~(lines x full-font) of the old output
    assert len(out) < 400 * 1024, len(out)
