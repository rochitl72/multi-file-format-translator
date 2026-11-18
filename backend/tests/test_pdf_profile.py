import io
from pathlib import Path

import fitz
import pytest
from PIL import Image

from bhashini_translate.pdf.profile import profile_pdf

SAMPLE = Path(__file__).resolve().parents[2] / "docs" / "samples" / "21787_Id-Ul-Zuha.pdf"


def _pdf(tmp_path, build):
    doc = fitz.open()
    build(doc)
    p = tmp_path / "t.pdf"
    doc.save(p)
    return str(p)


def test_digital_pdf_stays_digital(tmp_path):
    def b(doc):
        pg = doc.new_page()
        pg.insert_text((72, 72), "This page has plenty of real digital text on it for sure.")
    prof = profile_pdf(_pdf(tmp_path, b), "en")
    assert prof.decision == "digital"


def test_scanned_pdf_routes_to_ocr(tmp_path):
    def b(doc):
        img = Image.new("RGB", (600, 800), "white")
        buf = io.BytesIO(); img.save(buf, "PNG")
        for _ in range(2):
            pg = doc.new_page(width=600, height=800)
            pg.insert_image(pg.rect, stream=buf.getvalue())
    prof = profile_pdf(_pdf(tmp_path, b), "en")
    assert prof.decision == "ocr" and "scanned" in prof.reason


def test_blank_pdf_is_empty(tmp_path):
    prof = profile_pdf(_pdf(tmp_path, lambda d: d.new_page()), "en")
    assert prof.decision == "empty"


def test_legacy_font_detected_for_indic_source(tmp_path):
    def b(doc):
        pg = doc.new_page()
        # Latin-looking mojibake as legacy fonts produce, claimed to be Tamil.
        pg.insert_text((72, 72), "Fkjsdh aslkdj qwoeiu zmxncb poiuyt lkjhgf asdfgh")
    prof = profile_pdf(_pdf(tmp_path, b), "ta")
    assert prof.decision == "ocr" and "legacy" in prof.reason


@pytest.mark.skipif(not SAMPLE.exists(), reason="sample pdf missing")
def test_sample_pdf_profiles(tmp_path):
    prof = profile_pdf(str(SAMPLE), "en")
    assert prof.decision in {"digital", "ocr"}
