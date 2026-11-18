"""Wrong source language is caught before translation; damaged text layers are measured."""
import pytest

from bhashini_translate import langcheck, progress
from bhashini_translate.pdf.profile import corrupt_ratio

TAMIL = ["கணினி அறிவியல் மற்றும் பொறியியல் பள்ளி மாணவர்கள் ஆய்வு செய்தனர்."] * 3
HINDI = ["यह एक परीक्षण दस्तावेज़ है जिसमें पर्याप्त पाठ मौजूद है।"] * 3
ENGLISH = ["This is an English sentence with plenty of letters in it."] * 3


def test_tamil_labelled_english_switches_to_tamil():
    v = langcheck.check_source(TAMIL, "en")
    assert v.action == "switch" and v.src == "ta" and "Tamil" in v.notice


def test_english_labelled_tamil_switches_to_english():
    v = langcheck.check_source(ENGLISH, "ta")
    assert v.action == "switch" and v.src == "en"


def test_shared_script_asks_the_user():
    with pytest.raises(langcheck.SourceLanguageError) as e:
        langcheck.check_source(HINDI, "en")
    assert "Hindi" in str(e.value) and "Marathi" in str(e.value)


def test_correct_selection_mixed_and_short_text_are_left_alone():
    assert langcheck.check_source(TAMIL, "ta").action == "ok"
    assert langcheck.check_source(HINDI, "mr").action == "ok"  # same script, user knows best
    assert langcheck.check_source(["வணக்கம்"], "en").action == "ok"  # too little text
    mixed = TAMIL + ENGLISH * 2  # no dominant script
    assert langcheck.check_source(mixed, "en").action == "ok"


def test_pipeline_uses_corrected_language_and_reports_notice(tmp_path):
    from bhashini_translate.pipeline import translate_file

    seen = {}

    class Fake:
        device = "cpu"

        def translate(self, segs, src, tgt):
            seen["src"] = src
            return list(segs)

    f = tmp_path / "t.txt"
    f.write_text("\n".join(TAMIL), encoding="utf-8")
    notes = []
    with progress.listen(lambda *a: None, notes.append):
        translate_file(str(f), str(tmp_path / "out"), "en", ["ur"], translator=Fake())
    assert seen["src"] == "ta"
    assert notes and "Tamil" in notes[0]

    f.write_text("\n".join(HINDI), encoding="utf-8")
    with pytest.raises(langcheck.SourceLanguageError):
        translate_file(str(f), str(tmp_path / "out"), "en", ["ur"], translator=Fake())


def test_corrupt_ratio():
    good = "கணினி அறிவியல் மற்றும் பொறியியல் பள்ளி " * 5
    bad = "கட்\u00b9ப்பாட்\u00b7ற்கான ஒ\x9b µர்Òக்கான " * 5
    assert corrupt_ratio(good, "Taml") == 0.0
    assert corrupt_ratio(bad, "Taml") > 0.9
    assert corrupt_ratio("only english words here", "Taml") == 0.0
