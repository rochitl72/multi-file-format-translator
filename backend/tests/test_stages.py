"""The stage tracker behind the segmented progress bar."""
import pytest

from bhashini_translate import progress
from bhashini_translate.progress import Tracker


def test_percent_uses_weights_and_ignores_skipped_stages():
    t = Tracker()
    t.mark_done("queued", 10)
    t.skip("ocr", "real text")
    t.start("analyse"); t.finish("analyse")
    t.start("translate", total=100); t.tick("translate", 50)
    snap = t.snapshot()
    # queued 3 + analyse 5 done; translate 40 half; ocr removed from the total
    w_total = 3 + 5 + 3 + 8 + 40 + 14 + 2
    assert snap["pct"] == pytest.approx(100 * (3 + 5 + 20) / w_total, abs=0.2)


def test_percent_never_goes_backwards_and_caps_until_complete():
    t = Tracker()
    t.start("translate", total=10); t.tick("translate", 9)
    first = t.pct()
    t.start("ocr", total=10)  # a stage that turns out to be needed adds work
    assert t.pct() >= first
    t.complete()
    assert t.pct() == 100.0
    assert all(s["state"] in ("done", "skipped") for s in t.stages.values())


def test_start_and_finish_are_idempotent_and_time_is_recorded():
    t = Tracker()
    t.start("save"); first = t._t0["save"]
    t.start("save")
    assert t._t0["save"] == first
    t.finish("save", "2 KB"); t.finish("save", "other")
    assert t.stages["save"]["detail"] == "2 KB" and t.stages["save"]["t_ms"] is not None


def test_page_grid_follows_ocr_and_rebuild_pages():
    t = Tracker()
    t.set_pages(12)
    t.tick("ocr", 3, 12)
    assert t.pages == {"total": 12, "stage": "ocr", "done": 3}
    t.finish("ocr")
    assert t.pages["done"] == 12


def test_eta_only_while_translating():
    t = Tracker()
    assert t.eta_s() is None
    t.start("translate", total=100)
    t._t0["translate"] -= 10  # 10 s ago
    t.tick("translate", 25)
    assert 25 <= t.eta_s() <= 35  # 10 s per 25 items -> 30 s for the remaining 75


def test_fail_marks_the_running_stage_with_the_message():
    t = Tracker()
    t.start("language")
    t.fail("looks like Devanagari")
    s = t.stages["language"]
    assert s["state"] == "failed" and "Devanagari" in s["detail"]
    assert t.snapshot()["error"] == "looks like Devanagari"


def test_default_snapshot_for_queued_job():
    snap = progress.default_snapshot("queued", 3)
    q = snap["stages"][0]
    assert q["state"] == "active" and "2 ahead" in q["detail"]


def test_pipeline_marks_every_stage_for_a_text_file(tmp_path):
    from bhashini_translate.pipeline import translate_file

    class Fake:
        device = "cpu"

        def translate(self, segs, src, tgt):
            for i in range(1, len(segs) + 1):
                progress.report("translate", i, len(segs))
            return list(segs)

    f = tmp_path / "a.txt"
    f.write_text("hello world\nsecond line", encoding="utf-8")
    t = Tracker()
    with progress.track(t):
        translate_file(str(f), str(tmp_path / "o"), "en", ["ta"], translator=Fake())
    st = {k: v["state"] for k, v in t.stages.items()}
    assert st["analyse"] == "skipped" and st["ocr"] == "skipped"
    assert st["language"] == st["extract"] == st["translate"] == st["rebuild"] == st["save"] == "done"
    assert "segments" in t.stages["extract"]["detail"] and t.stages["save"]["detail"].endswith("KB")


def test_finished_stage_keeps_its_time_when_the_pipeline_re_enters_it():
    t = Tracker()
    t.start("extract"); t._t0["extract"] -= 2
    t.finish("extract", "10 segments")
    took = t.stages["extract"]["t_ms"]
    t.start("extract"); t.tick("extract", 1, 1); t.finish("extract")
    assert t.stages["extract"]["t_ms"] == took and t.stages["extract"]["detail"] == "10 segments"
