import csv
import io

from bhashini_translate.file_formats.csv import CsvHandler

HEAD = ["course_name", "id", "question", "answer", "explanation", "image", "video",
        "Video_link", "explanation_generation_status", "explanation_source_file"]


def _write(tmp_path, n=60):
    p = tmp_path / "in.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        for i in range(n):
            w.writerow([
                "Defensive driving", f"1.1.1.{i}", f"What should a driver do before step {i}?", "2",
                # explanation filled for the first 10 rows only
                "Press the brake pedal firmly before moving." if i < 10 else "",
                "No" if i % 7 else "Yes", "No",
                "https://coers.iitm.ac.in/aiale_vid/Automatic transmission.mp4",
                "SUCCESS" if i < 10 else "",
                "output_txt\\Defensive Driving\\Automatic transmission.txt" if i < 10 else "",
            ])
    return str(p)


def _run(tmp_path, **kw):
    h = CsvHandler()
    segs, ctx = h.extract(_write(tmp_path), **kw)
    out = list(csv.reader(io.StringIO(h.rebuild([f"T[{s}]" for s in segs], ctx))))
    return segs, out


def test_sparse_explanation_and_labels_are_translated(tmp_path):
    segs, out = _run(tmp_path)
    row = dict(zip(out[0], out[1]))
    assert row["explanation"].startswith("T[Press the brake")
    assert row["explanation_generation_status"] == "T[SUCCESS]"
    assert row["video"] == "T[No]" and dict(zip(out[0], out[2]))["image"] == "T[No]"
    assert "T[Yes]" in [r[5] for r in out[1:]]
    assert row["question"].startswith("T[")


def test_links_paths_ids_numbers_stay_untouched(tmp_path):
    _, out = _run(tmp_path)
    row = dict(zip(out[0], out[1]))
    assert row["Video_link"] == "https://coers.iitm.ac.in/aiale_vid/Automatic transmission.mp4"
    assert row["explanation_source_file"].startswith("output_txt\\")
    assert row["id"] == "1.1.1.0" and row["answer"] == "2"


def test_identical_cells_translated_once(tmp_path):
    segs, _ = _run(tmp_path)
    assert segs.count("No") == 1 and segs.count("SUCCESS") == 1 and len(segs) == len(set(segs))


def test_skip_columns_option(tmp_path):
    _, out = _run(tmp_path, skip_columns=["image"])
    assert dict(zip(out[0], out[2]))["image"] == "No"
