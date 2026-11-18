"""Generate the Bhashini code & pipeline walkthrough PPTX (formal light theme).

Run:
    .venv/bin/python scripts/build_walkthrough_ppt.py

Output: Bhashini_Code_Pipeline_Walkthrough.pptx (repo root).
"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Inches, Pt


# ---------- formal palette (matches HTML doc) ---------------------------------
NAVY = RGBColor(0x1F, 0x3A, 0x8A)      # primary accent
INK = RGBColor(0x1A, 0x22, 0x33)        # main text
MUTED = RGBColor(0x5B, 0x64, 0x73)      # secondary text
LINE = RGBColor(0xE2, 0xE6, 0xEC)       # border / divider
LINE_STRONG = RGBColor(0xCD, 0xD3, 0xDC)
BG = RGBColor(0xFF, 0xFF, 0xFF)
PANEL = RGBColor(0xF7, 0xF8, 0xFA)
CODE_BG = RGBColor(0xF4, 0xF6, 0xF9)
GOOD = RGBColor(0x04, 0x78, 0x57)
BAD = RGBColor(0xB9, 0x1C, 0x1C)
WARN = RGBColor(0xB4, 0x53, 0x09)

LANE_COLORS = {
    "csv":  RGBColor(0xB4, 0x53, 0x09),
    "tsv":  RGBColor(0x92, 0x40, 0x0E),
    "json": RGBColor(0x1E, 0x40, 0xAF),
    "html": RGBColor(0x6D, 0x28, 0xD9),
    "md":   RGBColor(0x04, 0x78, 0x57),
    "txt":  RGBColor(0x47, 0x55, 0x69),
    "tex":  RGBColor(0x9D, 0x17, 0x4D),
    "jsx":  RGBColor(0xA1, 0x62, 0x07),
    "pdf":  RGBColor(0xB9, 0x1C, 0x1C),
}

FONT_SANS = "Calibri"
FONT_MONO = "Consolas"

# 16:9 widescreen
SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

# layout constants
MARGIN_X = Inches(0.55)
TOP_BAND_H = Inches(0.55)


# ============================ helpers ========================================
def set_solid(shape, color: RGBColor) -> None:
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()


def set_border(shape, color: RGBColor = LINE, width_pt: float = 0.75) -> None:
    shape.line.color.rgb = color
    shape.line.width = Pt(width_pt)


def add_text_box(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    *,
    font_size: int = 14,
    bold: bool = False,
    color: RGBColor = INK,
    font: str = FONT_SANS,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
):
    tb = slide.shapes.add_textbox(left, top, width, height)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Emu(0)
    tf.margin_right = Emu(0)
    tf.margin_top = Emu(0)
    tf.margin_bottom = Emu(0)
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.color.rgb = color
    return tb


def add_rich_text(
    slide,
    left,
    top,
    width,
    height,
    paragraphs,
    *,
    margin: float = 0.1,
    bg: RGBColor | None = None,
    border: RGBColor | None = None,
    border_pt: float = 0.75,
):
    """paragraphs: list of either dict (one paragraph with runs) or list of runs.
    each run is dict with keys: text, size=12, bold=False, color=INK, font=FONT_SANS, italic=False.
    each paragraph dict can include: space_after=2, bullet=False, indent=0, runs=[...].
    """
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    if bg is not None:
        set_solid(box, bg)
    else:
        box.fill.background()
    if border is not None:
        set_border(box, border, border_pt)
    else:
        box.line.fill.background()

    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = MSO_ANCHOR.TOP

    for i, para in enumerate(paragraphs):
        if isinstance(para, dict):
            runs = para.get("runs", [])
            space_after = para.get("space_after", 2)
            indent = para.get("indent", 0)
            align = para.get("align", PP_ALIGN.LEFT)
            bullet = para.get("bullet", False)
        else:
            runs = para
            space_after = 2
            indent = 0
            align = PP_ALIGN.LEFT
            bullet = False

        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        if indent:
            p.level = indent
        for j, r in enumerate(runs):
            if j == 0 and bullet:
                run = p.add_run()
                run.text = "•  "
                run.font.name = FONT_SANS
                run.font.size = Pt(r.get("size", 12))
                run.font.color.rgb = NAVY
            run = p.add_run()
            run.text = r.get("text", "")
            run.font.name = r.get("font", FONT_SANS)
            run.font.size = Pt(r.get("size", 12))
            run.font.bold = r.get("bold", False)
            run.font.italic = r.get("italic", False)
            run.font.color.rgb = r.get("color", INK)
    return box


def slide_header(slide, kicker: str, title: str) -> None:
    # kicker (uppercase)
    add_text_box(
        slide,
        MARGIN_X,
        Inches(0.45),
        Inches(12),
        Inches(0.3),
        kicker.upper(),
        font_size=10,
        bold=True,
        color=NAVY,
    )
    # title
    add_text_box(
        slide,
        MARGIN_X,
        Inches(0.72),
        Inches(12),
        Inches(0.55),
        title,
        font_size=24,
        bold=True,
        color=INK,
    )
    # underline
    rect = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(1.34), Inches(0.5), Emu(20000)
    )
    set_solid(rect, NAVY)


def slide_footer(slide, page_num: int, total: int, label: str = "Bhashini · Code & Pipeline Walkthrough") -> None:
    add_text_box(
        slide,
        MARGIN_X,
        Inches(7.1),
        Inches(8),
        Inches(0.3),
        label,
        font_size=9,
        color=MUTED,
    )
    add_text_box(
        slide,
        Inches(11.5),
        Inches(7.1),
        Inches(1.3),
        Inches(0.3),
        f"{page_num:02d} / {total:02d}",
        font_size=9,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )


def add_card(slide, left, top, width, height, title: str, body_paragraphs,
             accent: RGBColor = NAVY, file_label: str | None = None):
    # accent bar on top
    bar_h = Inches(0.06)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, bar_h)
    set_solid(bar, accent)

    card = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, left, top + bar_h, width, height - bar_h
    )
    set_solid(card, BG)
    set_border(card, LINE, 0.75)

    inner_x = left + Inches(0.18)
    inner_w = width - Inches(0.36)
    cursor = top + bar_h + Inches(0.14)

    add_text_box(
        slide, inner_x, cursor, inner_w, Inches(0.32),
        title, font_size=14, bold=True, color=accent,
    )
    cursor += Inches(0.34)

    if file_label:
        add_text_box(
            slide, inner_x, cursor, inner_w, Inches(0.24),
            file_label, font_size=10, color=MUTED, font=FONT_MONO,
        )
        cursor += Inches(0.26)

    remaining_h = top + height - cursor - Inches(0.14)
    add_rich_text(
        slide, inner_x, cursor, inner_w, remaining_h,
        body_paragraphs, margin=0,
    )


# ============================ slide builders =================================
def add_blank_slide(prs):
    blank = prs.slide_layouts[6]
    return prs.slides.add_slide(blank)


def slide_title(prs):
    slide = add_blank_slide(prs)
    # left navy band
    band = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.32), SLIDE_H
    )
    set_solid(band, NAVY)

    # kicker
    add_text_box(
        slide, Inches(0.9), Inches(1.6), Inches(11), Inches(0.4),
        "TECHNICAL WALKTHROUGH",
        font_size=12, bold=True, color=NAVY,
    )
    # title
    add_text_box(
        slide, Inches(0.9), Inches(2.0), Inches(11), Inches(1.2),
        "Bhashini File Translator",
        font_size=40, bold=True, color=INK,
    )
    # subtitle
    add_text_box(
        slide, Inches(0.9), Inches(3.05), Inches(11), Inches(0.9),
        "Code architecture and translation pipeline — end-to-end",
        font_size=18, color=MUTED,
    )
    # rule
    rule = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(3.95), Inches(1.5), Emu(15000)
    )
    set_solid(rule, NAVY)
    # description
    add_text_box(
        slide, Inches(0.9), Inches(4.15), Inches(11.5), Inches(2.0),
        "A walkthrough of the backend code, format drivers, and the\n"
        "NMT translation pipeline that powers translation of text,\n"
        "structured, and binary documents into the 22 scheduled\n"
        "Indian languages.",
        font_size=15, color=INK,
    )
    # footer
    add_text_box(
        slide, Inches(0.9), Inches(6.85), Inches(11), Inches(0.3),
        "FastAPI · Vite + React · CTranslate2 · IIITH onemtbig · PyMuPDF · Babel AST",
        font_size=10, color=MUTED, font=FONT_MONO,
    )


def slide_agenda(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 01", "Agenda")

    items = [
        ("01", "System overview", "What Bhashini Translator does and how it is organised."),
        ("02", "Repository layout", "Top-level folders, packages, and entry points."),
        ("03", "Technology stack", "Python, Node, models, fonts, and supporting libraries."),
        ("04", "End-to-end pipeline", "The eight steps that run for every file translated."),
        ("05", "Per-format extract drivers", "How each file type isolates user-visible content."),
        ("06", "Neural translation core", "PII guard, cache, and the IIITH onemtbig model."),
        ("07", "Rebuild and write", "Reassembling translated output without losing structure."),
        ("08", "Service surface & operations", "Backend API, frontend, and runtime characteristics."),
    ]

    y = Inches(1.65)
    row_h = Inches(0.55)
    for idx, (n, h, sub) in enumerate(items):
        # number
        add_text_box(
            slide, MARGIN_X, y, Inches(0.7), row_h,
            n, font_size=22, bold=True, color=NAVY, font=FONT_MONO,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        # heading
        add_text_box(
            slide, Inches(1.4), y + Inches(0.04), Inches(4.5), Inches(0.3),
            h, font_size=15, bold=True, color=INK,
        )
        # sub
        add_text_box(
            slide, Inches(1.4), y + Inches(0.3), Inches(11), Inches(0.3),
            sub, font_size=12, color=MUTED,
        )
        # divider
        if idx < len(items) - 1:
            rect = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, MARGIN_X, y + row_h + Inches(0.04),
                Inches(12.2), Emu(6000),
            )
            set_solid(rect, LINE)
        y += row_h + Inches(0.08)

    slide_footer(slide, 2, total)


def slide_system_overview(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 02", "System overview")

    add_text_box(
        slide, MARGIN_X, Inches(1.55), Inches(12.2), Inches(0.6),
        "Three layers cooperate to translate user-visible content while preserving structure, code, and layout.",
        font_size=13, color=MUTED,
    )

    boxes = [
        ("Frontend", "Vite + React (TypeScript)", NAVY,
         "Web UI that uploads files, polls jobs, and presents downloads. "
         "Proxies /api and /health to the backend during development on port 5173."),
        ("Backend API", "FastAPI + SQLite job queue", NAVY,
         "Receives uploads, persists jobs, and orchestrates translation in a worker thread. "
         "Also exposes a synchronous JSON translate endpoint for direct payloads."),
        ("Translation core", "bhashini_translate (Python package)", NAVY,
         "Owns the format registry, per-format drivers, the NMT translator, and the PDF font stack. "
         "Used by both the API and the CLI."),
    ]

    x = MARGIN_X
    y = Inches(2.25)
    w = Inches(4.0)
    h = Inches(3.2)
    gap = Inches(0.13)

    for i, (title, sub, accent, body) in enumerate(boxes):
        lx = x + i * (w + gap)
        paragraphs = [
            [{"text": sub, "size": 11, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": body, "size": 12, "color": INK}],
        ]
        add_card(slide, lx, y, w, h, title, paragraphs, accent=accent)

    # data flow caption
    add_text_box(
        slide, MARGIN_X, Inches(5.7), Inches(12.2), Inches(0.4),
        "Data flow:  upload  →  job queue  →  format driver  →  NMT model  →  rebuilt file  →  download",
        font_size=12, bold=True, color=INK, font=FONT_MONO, align=PP_ALIGN.CENTER,
    )
    add_text_box(
        slide, MARGIN_X, Inches(6.1), Inches(12.2), Inches(0.5),
        "Same code path is reused by the CLI (python -m bhashini_translate) so the pipeline has a single source of truth.",
        font_size=11, color=MUTED, align=PP_ALIGN.CENTER,
    )

    slide_footer(slide, 3, total)


def slide_repo_layout(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 03", "Repository layout")

    tree = (
        "bhashini/\n"
        "├── README.md\n"
        "├── TRANSLATION_FLOW.md          # numbered file order, per-file pipeline\n"
        "├── BACKEND_TRANSLATION_ARCHITECTURE.html\n"
        "├── requirements.txt             # Python deps\n"
        "├── package.json                 # `npm run dev`  →  scripts/dev.sh\n"
        "├── scripts/\n"
        "│   └── dev.sh                   # Sets PYTHONPATH; runs uvicorn + Vite\n"
        "├── frontend/                    # Vite + React UI (:5173)\n"
        "├── backend/\n"
        "│   ├── app.py                   # FastAPI service · job queue · downloads\n"
        "│   ├── tools/\n"
        "│   │   └── extract_jsx.js       # Babel AST extractor for JSX/TSX/JS/TS\n"
        "│   └── bhashini_translate/      # CLI + pipeline + format drivers\n"
        "│       ├── cli.py · __main__.py\n"
        "│       ├── pipeline.py          # extract → translate → rebuild → write\n"
        "│       ├── format_registry.py   # extension  →  driver class\n"
        "│       ├── translator.py        # PII guard, cache, batching\n"
        "│       ├── iiith_onemtbig.py    # model interface, language IDs\n"
        "│       ├── languages.py · fonts.py · paths.py\n"
        "│       ├── file_formats/        # csv · tsv · json · html · md · txt · tex · jsx · …\n"
        "│       └── pdf/                 # handler · inplace · reflow · font_mapping\n"
        "├── bhashini_iiith-2/            # NMT weights  (CTranslate2 + SentencePiece)\n"
        "└── var/                         # runtime artefacts  (gitignored)\n"
    )

    add_rich_text(
        slide,
        MARGIN_X, Inches(1.6), Inches(12.2), Inches(5.4),
        [[{"text": tree, "size": 12.5, "color": INK, "font": FONT_MONO}]],
        margin=0.18, bg=PANEL, border=LINE,
    )

    slide_footer(slide, 4, total)


def slide_stack(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 04", "Technology stack")

    sections = [
        ("Runtime", "What the project runs on", [
            ("Python", "3.11+ (tested on 3.11)"),
            ("Node.js", "18+ (only for JSX/TSX extraction)"),
            ("Tesseract", "Optional · scanned-PDF OCR"),
        ]),
        ("Python libraries", "Installed via requirements.txt", [
            ("FastAPI · uvicorn", "HTTP service and job queue"),
            ("ctranslate2 · sentencepiece", "NMT inference"),
            ("PyMuPDF (fitz)", "PDF read · redact · rebuild"),
            ("beautifulsoup4 · lxml", "HTML / XHTML DOM parsing"),
            ("pytesseract · Pillow", "Optional OCR path"),
            ("tqdm · chardet", "CLI utilities"),
        ]),
        ("Frontend & tools", "JavaScript dependencies", [
            ("Vite + React", "Web UI"),
            ("@babel/parser · traverse", "JSX/TSX AST extractor"),
        ]),
        ("Models & fonts", "Bundled or auto-downloaded", [
            ("IIITH onemtbig", "Multilingual NMT (CTranslate2 + SPM)"),
            ("Noto · Mukta Malar · Latha", "PDF glyph coverage for Indic scripts"),
        ]),
    ]

    # 2x2 grid of cards
    x0 = MARGIN_X
    y0 = Inches(1.55)
    w = Inches(6.05)
    h = Inches(2.6)
    gap_x = Inches(0.1)
    gap_y = Inches(0.16)

    for i, (title, sub, items) in enumerate(sections):
        col = i % 2
        row = i // 2
        lx = x0 + col * (w + gap_x)
        ly = y0 + row * (h + gap_y)

        paragraphs = [[{"text": sub, "size": 11, "color": MUTED, "font": FONT_MONO}],
                      [{"text": "", "size": 3}]]
        for label, desc in items:
            paragraphs.append([
                {"text": f"{label}", "size": 12, "bold": True, "color": INK},
                {"text": f"  ·  {desc}", "size": 12, "color": MUTED},
            ])
        add_card(slide, lx, ly, w, h, title, paragraphs, accent=NAVY)

    slide_footer(slide, 5, total)


def slide_pipeline_overview(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 05", "End-to-end pipeline · the eight steps")

    add_text_box(
        slide, MARGIN_X, Inches(1.55), Inches(12.2), Inches(0.5),
        "Steps 1 – 8 run for every file translated. Step 0 happens once at import time and only fills the registry.",
        font_size=12, color=MUTED,
    )

    steps = [
        ("0", "Registration", "file_formats/__init__.py", "Each driver registers itself with format_registry."),
        ("1", "Entry point", "backend/app.py · cli.py", "HTTP POST /api/jobs or CLI invocation."),
        ("2", "Orchestration", "pipeline.py · translate_file()", "Resolve handler, run extract / translate / rebuild."),
        ("3", "Language normalisation", "languages.py · iiith_onemtbig.py", "Map user input to ISO and model key."),
        ("4", "Format dispatch", "format_registry.get_handler()", "Pick driver by file extension."),
        ("5", "Extract", "file_formats/<driver>.py", "Build segments + opaque context."),
        ("6", "Neural translate", "translator.py · iiith_onemtbig.py", "PII guard, cache, CT2 decode."),
        ("7", "Second extract", "pipeline.py", "Fresh context for per-language rebuild."),
        ("8", "Rebuild & write", "<driver>.rebuild() · pipeline.py", "Reassemble file and write under out_dir/<lang>/."),
    ]

    y = Inches(2.15)
    h = Inches(0.5)
    for i, (n, title, file_label, body) in enumerate(steps):
        # number badge
        badge = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, MARGIN_X, y, Inches(0.55), h,
        )
        set_solid(badge, NAVY)
        set_border(badge, NAVY, 0)
        add_text_box(
            slide, MARGIN_X, y, Inches(0.55), h,
            n, font_size=18, bold=True, color=BG,
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE,
        )
        # title
        add_text_box(
            slide, Inches(1.15), y, Inches(2.7), h,
            title, font_size=13, bold=True, color=INK,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        # file
        add_text_box(
            slide, Inches(3.9), y, Inches(3.4), h,
            file_label, font_size=10.5, color=MUTED, font=FONT_MONO,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        # body
        add_text_box(
            slide, Inches(7.4), y, Inches(5.4), h,
            body, font_size=12, color=INK,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        # row divider
        if i < len(steps) - 1:
            rect = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, MARGIN_X, y + h + Inches(0.0),
                Inches(12.2), Emu(4000),
            )
            set_solid(rect, LINE)
        y += h + Inches(0.02)

    slide_footer(slide, 6, total)


def slide_entry_orchestration(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Steps 1 – 2", "Entry points and orchestration")

    # left card — entry points
    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Step 1 · Entry points",
        [
            [{"text": "backend/app.py · backend/bhashini_translate/cli.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "HTTP — POST /api/jobs", "size": 13, "bold": True, "color": INK}],
            [{"text": "Multipart upload → SQLite job row → background worker calls translate_file(). Polling via GET /api/jobs/{id}; download via /api/jobs/{id}/download.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "HTTP — POST /api/translate/json", "size": 13, "bold": True, "color": INK}],
            [{"text": "Synchronous JSON-in / JSON-out path; writes a temp file then routes through the same translate_file().",
              "size": 12, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "CLI — python -m bhashini_translate", "size": 13, "bold": True, "color": INK}],
            [{"text": "translate_file (single file) and translate_directory (whole tree) share the API code path.",
              "size": 12, "color": INK}],
        ],
        accent=NAVY,
    )

    # right card — orchestration
    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "Step 2 · Orchestration",
        [
            [{"text": "backend/bhashini_translate/pipeline.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "translate_file() drives one file through:", "size": 12.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "1.  get_handler(path)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "2.  _extract_kwargs() (options for the driver)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "3.  handler.extract()           (first pass)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "4.  translator.translate(...)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "5.  handler.extract()           (fresh ctx)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "6.  inject target_lang / pdf_opts", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "7.  handler.rebuild(...)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "8.  write to out_dir/<lang>/...", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 6}],
            [{"text": "Directory mode (translate_directory) walks the tree, calls translate_file per supported file, and shutil.copy2 anything unsupported into each language tree.",
              "size": 11.5, "color": MUTED, "italic": True}],
        ],
        accent=NAVY,
    )

    slide_footer(slide, 7, total)


def slide_language_registry(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Steps 3 – 4", "Language normalisation and format dispatch")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Step 3 · Language normalisation",
        [
            [{"text": "languages.py · iiith_onemtbig.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "normalize_lang() turns user input into canonical ISO:", "size": 12.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "  \"Hindi\"        →  hi", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "  \"hin_Deva\"     →  hi", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "  \"hi-IN\"        →  hi", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 6}],
            [{"text": "onemt_lang_key() then maps ISO → IIITH onemtbig key (e.g. hin_Deva) and assert_onemt_supports() guards against unsupported pairs.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "Targets: 22 scheduled Indian languages plus English (auto-detected for round-trip).",
              "size": 12, "color": MUTED, "italic": True}],
        ],
        accent=NAVY,
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "Step 4 · Format dispatch",
        [
            [{"text": "format_registry.py · file_formats/__init__.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Import-time side effect:", "size": 12.5, "color": INK}],
            [{"text": "file_formats/__init__.py imports each driver module; each module calls register(Handler()).",
              "size": 12, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "Lookup at runtime:", "size": 12.5, "color": INK}],
            [{"text": "get_handler(path) reads the extension and returns the registered BaseHandler instance.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "Driver contract:", "size": 12.5, "color": INK}],
            [{"text": "  segments, ctx = handler.extract(path, ...)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "  output         = handler.rebuild(translated, ctx)", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "rebuild() returns str for text formats and bytes when handler.binary = True (PDF).",
              "size": 11.5, "color": MUTED, "italic": True}],
        ],
        accent=NAVY,
    )

    slide_footer(slide, 8, total)


def slide_extract_tabular(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 5 · Extract", "Tabular drivers — CSV and TSV")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "CSV  ·  .csv",
        [
            [{"text": "file_formats/csv.py + tabular_common.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "csv.reader(delimiter=\",\") — header row preserved verbatim.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Column selection", "size": 12, "bold": True, "color": INK}],
            [{"text": "If --columns is passed, only those columns translate. Otherwise detect_text_columns() samples the first 50 rows; a column is kept iff at least one quarter of cells satisfy _looks_like_text().",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Skipped automatically", "size": 12, "bold": True, "color": INK}],
            [{"text": "Numbers · ISO dates · URLs · emails · UUIDs · booleans · ID-like ALL_CAPS / SKU strings.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 12, "bold": True, "color": INK}],
            [{"text": "rows[ri][ci] = translated  →  csv.writer(delimiter=\",\", lineterminator=\"\\n\").",
              "size": 12, "color": INK, "font": FONT_MONO}],
        ],
        accent=LANE_COLORS["csv"],
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "TSV  ·  .tsv",
        [
            [{"text": "file_formats/tsv.py + tabular_common.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Reuses the same TabularHandler with delimiter=\"\\t\".",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Identical heuristics", "size": 12, "bold": True, "color": INK}],
            [{"text": "Same _looks_like_text() skip rules. No driver-specific code.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 12, "bold": True, "color": INK}],
            [{"text": "csv.writer(delimiter=\"\\t\"). Tab delimiter preserved end-to-end.",
              "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 8}],
            [{"text": "Packages: stdlib csv · re · io. No third-party dependency for these drivers.",
              "size": 11.5, "color": MUTED, "italic": True}],
        ],
        accent=LANE_COLORS["tsv"],
    )

    slide_footer(slide, 9, total)


def slide_extract_json_html(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 5 · Extract", "JSON and HTML / XHTML")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "JSON  ·  .json",
        [
            [{"text": "file_formats/json_format.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "json.loads() → deepcopy(root). DFS via _walk_strings() collects only string leaves where _looks_like_text() is true (re-uses CSV heuristics).",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Optional json_keys=[...] restricts traversal to chosen top-level keys (_walk_filtered_roots).",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Preserved", "size": 12, "bold": True, "color": INK}],
            [{"text": "All keys · numbers · booleans · null · tree shape and ordering.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 12, "bold": True, "color": INK}],
            [{"text": "Deepcopy again, _set_at(root, path, translated) per entry, then json.dumps(ensure_ascii=False, indent=2).",
              "size": 12, "color": INK, "font": FONT_MONO}],
        ],
        accent=LANE_COLORS["json"],
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "HTML / HTM / XHTML",
        [
            [{"text": "file_formats/html_document.py · bs4 + lxml",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "BeautifulSoup(html, \"lxml\"). soup.find_all(string=True) walks every text node; ancestors checked against SKIP_TAGS.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Never translated", "size": 12, "bold": True, "color": BAD}],
            [{"text": "script · style · code · pre · kbd · samp · var · noscript · template; tag names · comments · doctype.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Translated attributes (whitelist)", "size": 12, "bold": True, "color": GOOD}],
            [{"text": "alt · title · placeholder · aria-label · aria-placeholder · aria-description · aria-roledescription · summary; plus <input type=\"submit|button|reset\"> value and <meta name=\"description|keywords\"> content.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 12, "bold": True, "color": INK}],
            [{"text": "NavigableString replacement preserving original whitespace; tag[attr] = translated; final str(soup).",
              "size": 12, "color": INK}],
        ],
        accent=LANE_COLORS["html"],
    )

    slide_footer(slide, 10, total)


def slide_extract_md_txt_tex(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 5 · Extract", "Markdown, plain text, and LaTeX")

    # 3 columns
    x = MARGIN_X
    y = Inches(1.6)
    w = Inches(3.96)
    h = Inches(5.3)
    gap = Inches(0.13)

    add_card(
        slide, x, y, w, h, "Markdown  ·  .md",
        [
            [{"text": "file_formats/markdown.py + line_text_common.py",
              "size": 10, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Line-by-line state machine over splitlines(keepends=True).",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Skip", "size": 11.5, "bold": True, "color": BAD}],
            [{"text": "Fenced code (``` / ~~~) including the fences; indented blocks (4-space / tab).",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Translate", "size": 11.5, "bold": True, "color": GOOD}],
            [{"text": "Headings · paragraphs · list items · quotes.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 11.5, "bold": True, "color": INK}],
            [{"text": "LineBasedTextHandler.rebuild keeps leading whitespace and line endings, so list markers and heading prefixes remain intact.",
              "size": 11.5, "color": INK}],
        ],
        accent=LANE_COLORS["md"],
    )

    add_card(
        slide, x + (w + gap), y, w, h, "Plain text  ·  .txt",
        [
            [{"text": "file_formats/txt.py + line_text_common.py",
              "size": 10, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Every non-blank line becomes one segment; blank lines untouched.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 11.5, "bold": True, "color": INK}],
            [{"text": "Translated line replaces the planned line in place; leading whitespace (indentation) and trailing newline characters preserved.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 6}],
            [{"text": "Packages", "size": 11.5, "bold": True, "color": INK}],
            [{"text": "stdlib only.", "size": 11.5, "color": INK, "font": FONT_MONO}],
        ],
        accent=LANE_COLORS["txt"],
    )

    add_card(
        slide, x + 2 * (w + gap), y, w, h, "LaTeX  ·  .tex",
        [
            [{"text": "file_formats/tex.py",
              "size": 10, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Hand-rolled streaming parser — no full TeX engine. Tracks env_stack, in_math, pending_skip_groups; flush_buf() emits each plain text run as a segment.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Never translated", "size": 11.5, "bold": True, "color": BAD}],
            [{"text": "Preamble · math ($ $$ \\( \\[) · verbatim · lstlisting · minted · equation/align/gather · \\href first group · \\url · \\includegraphics · \\input · comments · length units · single-token strings ≤3 chars.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "PII preservation", "size": 11.5, "bold": True, "color": WARN}],
            [{"text": "_SENSITIVE_RE slices each run so emails and phone numbers bypass the model and reappear byte-for-byte.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 11.5, "bold": True, "color": INK}],
            [{"text": "Replace spans highest-offset first; auto-inject fontspec + \\setmainfont when Indic glyphs (U+0900..U+0D7F) are detected.",
              "size": 11.5, "color": INK}],
        ],
        accent=LANE_COLORS["tex"],
    )

    slide_footer(slide, 11, total)


def slide_extract_jsx(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 5 · Extract", "JSX · TSX · JS · TS — Babel AST")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Python side · JsxSourceHandler",
        [
            [{"text": "file_formats/jsx_common.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "_ensure_node() verifies that node is on PATH, then shells out:",
              "size": 12, "color": INK}],
            [{"text": "subprocess.run([\"node\", TOOLS_JSX_EXTRACTOR, path], ...)",
              "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "The driver reads the JSON list of {start, end, kind, value} spans plus the source bytes; segments = stripped values.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Rebuild", "size": 12, "bold": True, "color": INK}],
            [{"text": "Replace spans highest-offset first. JSXText keeps its original leading and trailing whitespace; StringLiteral is JSON-encoded via json.dumps(ensure_ascii=False) so quotes and escapes stay valid JavaScript.",
              "size": 12, "color": INK}],
        ],
        accent=LANE_COLORS["jsx"],
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "Node side · extract_jsx.js",
        [
            [{"text": "backend/tools/extract_jsx.js",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "@babel/parser + @babel/traverse walk the AST. Only two kinds of nodes are emitted:",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "  · JSXText", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "    Visible text between JSX tags.",
              "size": 11.5, "color": INK}],
            [{"text": "  · StringLiteral", "size": 12, "color": INK, "font": FONT_MONO}],
            [{"text": "    Only when the string is the value of a whitelisted JSX attribute.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Whitelist", "size": 12, "bold": True, "color": GOOD}],
            [{"text": "alt · title · placeholder · label · summary · aria-label · aria-placeholder · aria-description · aria-roledescription.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Never translated", "size": 12, "bold": True, "color": BAD}],
            [{"text": "Identifiers · tag names · imports / exports · className · id · href · src · key · ref · style · data-* · on*; strings outside JSX attributes; expressions inside { … }; comments.",
              "size": 11.5, "color": INK}],
        ],
        accent=LANE_COLORS["jsx"],
    )

    slide_footer(slide, 12, total)


def slide_extract_pdf(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 5 · Extract", "PDF — born-digital and OCR")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Born-digital path · inplace.extract",
        [
            [{"text": "pdf/handler.py · pdf/inplace.py · pdf/font_mapping.py",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "PyMuPDF (fitz) is lazy-imported. page.get_text(\"dict\") gives blocks → lines → spans. Reading order is restored by _sort_blocks_reading_order.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Per line, the driver collects", "size": 12, "bold": True, "color": INK}],
            [{"text": "  · bbox · max font size · text colour", "size": 11.5, "color": INK}],
            [{"text": "  · font flags and all source font names", "size": 11.5, "color": INK}],
            [{"text": "  · family / weight via classify_source_fonts()", "size": 11.5, "color": INK}],
            [{"text": "  · horizontal alignment and vertical centring inferred from geometry (helps with tables)", "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "One segment = one PDF text line; plan stores all metadata for rebuild.",
              "size": 11.5, "color": MUTED, "italic": True}],
        ],
        accent=LANE_COLORS["pdf"],
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "OCR fallback · reflow.extract",
        [
            [{"text": "pdf/reflow.py · pytesseract · Pillow",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "When ocr=True and the PDF has no digital text, the OCR path runs:",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "  1.  page.get_pixmap() at 200 DPI", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  2.  pytesseract.image_to_string()", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  3.  split into paragraphs", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  4.  one segment per paragraph", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Trade-off", "size": 12, "bold": True, "color": WARN}],
            [{"text": "Layout is not preserved on the OCR path. Rebuild emits fresh A4 pages typeset with the target-language font; figures, tables, and rules in the original are not retained.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Requires the system tesseract binary (and the relevant language packs for Indic OCR).",
              "size": 11, "color": MUTED, "italic": True}],
        ],
        accent=LANE_COLORS["pdf"],
    )

    slide_footer(slide, 13, total)


def slide_translator(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Step 6", "Neural translation core")

    add_text_box(
        slide, MARGIN_X, Inches(1.55), Inches(12.2), Inches(0.5),
        "Single NMT pass per file, after Step 5. All format drivers share this code path.",
        font_size=12, color=MUTED,
    )

    cards = [
        ("6.1  ·  PII guard",
         "translator.py · _pii_preserving_segments / _pii_rebuild",
         [
            [{"text": "_SENSITIVE_RE combines:", "size": 12, "color": INK}],
            [{"text": "  ·  _EMAIL_RE", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  ·  _PHONE_RE (≥ 8 digits)", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  ·  _AADHAAR_RE (12 digits)", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "  ·  _PAN_RE (5L 4D 1L)", "size": 11.5, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Each input string is sliced into translatable fragments between matches. The matches bypass the model and are spliced back byte-for-byte during rebuild.",
              "size": 11.5, "color": INK}],
         ]),
        ("6.2  ·  Cache and batching",
         "translator.py · Translator.translate()",
         [
            [{"text": "Per-instance dict cache keyed by (src, tgt, text).",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Repeated strings (e.g. \"Submit\" across many React components) cost the model once; cache lives across files so translate_directory is fast.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "iiith_onemtbig.split_into_sentence_chunks() chunks long inputs at \u0964 / \".\" boundaries (≤ 5 sentences per chunk; sub-word cap = 254).",
              "size": 11.5, "color": INK}],
         ]),
        ("6.3  ·  Model invocation",
         "iiith_onemtbig.py · bhashini_iiith-2/",
         [
            [{"text": "Tokeniser", "size": 12, "bold": True, "color": INK}],
            [{"text": "SentencePiece (onemtbig_spm.model).", "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Control prefix", "size": 12, "bold": True, "color": INK}],
            [{"text": "###Translate$$<Family+SrcFlores>-to-<Family+TgtFlores>### …",
              "size": 11, "color": INK, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "Decoder", "size": 12, "bold": True, "color": INK}],
            [{"text": "ctranslate2.Translator.translate_iterable(beam_size=5, replace_unknowns=True). Device controlled by BHASHINI_DEVICE.",
              "size": 11.5, "color": INK}],
         ]),
    ]

    x = MARGIN_X
    y = Inches(2.1)
    w = Inches(4.0)
    h = Inches(4.7)
    gap = Inches(0.13)

    for i, (title, sub, body) in enumerate(cards):
        lx = x + i * (w + gap)
        add_card(slide, lx, y, w, h, title, body, accent=NAVY, file_label=sub)

    slide_footer(slide, 14, total)


def slide_rebuild(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Steps 7 – 8", "Rebuild and write")

    cards = [
        ("Step 7 · Fresh context",
         "pipeline.py · second extract pass",
         [
            [{"text": "translate_file calls handler.extract() a second time so PDF (and any other driver that mutates context during rebuild) starts each target language from a clean plan.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "For drivers where handler.needs_target_lang is true (PDF), the pipeline injects target_lang and merges pdf_opts (e.g. pdf_fit ∈ {standard, gentle}) into the context.",
              "size": 12, "color": INK}],
         ]),
        ("Step 8 · Rebuild — text drivers",
         "file_formats/<driver>.py · returns str",
         [
            [{"text": "CSV · TSV · JSON · HTML · MD · TXT · TeX · JSX / TSX / JS / TS all return str.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Each driver re-uses its extract-time plan to splice translations back into the exact byte positions, preserving whitespace, indentation, and original syntax.",
              "size": 12, "color": INK}],
         ]),
        ("Step 8 · Rebuild — PDF",
         "pdf/inplace.py · pdf/reflow.py · returns bytes",
         [
            [{"text": "In-place (default)", "size": 12, "bold": True, "color": INK}],
            [{"text": "Add a white redact annot per line bbox · apply_redactions(images=NONE, graphics=NONE) wipes only the text · re-typeset with HarfBuzz (Indic) or TextWriter (Latin) via shrink-to-fit.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Reflow (OCR path)", "size": 12, "bold": True, "color": INK}],
            [{"text": "New A4 pages from fitz.TextWriter.fill_textbox using fonts.font_for_iso(target_lang).",
              "size": 11.5, "color": INK}],
         ]),
    ]

    x = MARGIN_X
    y = Inches(1.6)
    w = Inches(4.0)
    h = Inches(4.5)
    gap = Inches(0.13)

    for i, (title, sub, body) in enumerate(cards):
        lx = x + i * (w + gap)
        add_card(slide, lx, y, w, h, title, body, accent=NAVY, file_label=sub)

    # write box
    add_rich_text(
        slide, MARGIN_X, Inches(6.25), Inches(12.2), Inches(0.7),
        [[
            {"text": "Write  ·  ", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO},
            {"text": "Single-file:  out_dir/<lang>/<original_filename>.   ", "size": 12, "color": INK, "font": FONT_MONO},
            {"text": "Directory:  out_dir/<lang>/<rel_path>/…  (unsupported files shutil.copy2-ed verbatim).",
             "size": 12, "color": INK, "font": FONT_MONO},
        ]],
        margin=0.18, bg=PANEL, border=LINE,
    )

    slide_footer(slide, 15, total)


def slide_backend_api(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 06", "Backend API surface")

    rows = [
        ("POST", "/api/jobs", "Multipart upload + form fields", "Returns job id; persisted in SQLite under var/backend/."),
        ("GET", "/api/jobs/{id}", "Poll status", "Reports status, elapsed time, and queue position."),
        ("GET", "/api/jobs/{id}/download", "Stream output", "Sends the rebuilt file with a sensible MIME type."),
        ("POST", "/api/translate/json", "Synchronous JSON pipe", "Body: {src, to, document, json_keys?}; response: same shape with translated strings."),
        ("GET", "/health", "Liveness check", "Used by the Vite dev proxy and external health checks."),
        ("GET", "/api/languages", "Language metadata", "Returns the canonical ISO list and the model id."),
    ]

    # table header
    add_text_box(slide, MARGIN_X, Inches(1.6), Inches(1.0), Inches(0.4),
                 "METHOD", font_size=10, bold=True, color=NAVY)
    add_text_box(slide, Inches(1.6), Inches(1.6), Inches(2.6), Inches(0.4),
                 "PATH", font_size=10, bold=True, color=NAVY)
    add_text_box(slide, Inches(4.3), Inches(1.6), Inches(3.5), Inches(0.4),
                 "PURPOSE", font_size=10, bold=True, color=NAVY)
    add_text_box(slide, Inches(7.9), Inches(1.6), Inches(5.0), Inches(0.4),
                 "NOTES", font_size=10, bold=True, color=NAVY)

    rule = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(1.97), Inches(12.2), Emu(9000)
    )
    set_solid(rule, NAVY)

    y = Inches(2.08)
    row_h = Inches(0.62)
    for method, path, purpose, note in rows:
        # method pill
        pill = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, MARGIN_X, y + Inches(0.13), Inches(0.85), Inches(0.32)
        )
        set_solid(pill, NAVY)
        add_text_box(slide, MARGIN_X, y + Inches(0.13), Inches(0.85), Inches(0.32),
                     method, font_size=10.5, bold=True, color=BG,
                     align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE,
                     font=FONT_MONO)
        # path
        add_text_box(slide, Inches(1.6), y, Inches(2.6), row_h,
                     path, font_size=12, color=INK, font=FONT_MONO,
                     anchor=MSO_ANCHOR.MIDDLE)
        # purpose
        add_text_box(slide, Inches(4.3), y, Inches(3.5), row_h,
                     purpose, font_size=12, bold=True, color=INK,
                     anchor=MSO_ANCHOR.MIDDLE)
        # note
        add_text_box(slide, Inches(7.9), y, Inches(5.0), row_h,
                     note, font_size=11.5, color=MUTED,
                     anchor=MSO_ANCHOR.MIDDLE)
        # divider
        rect = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, MARGIN_X, y + row_h, Inches(12.2), Emu(4000)
        )
        set_solid(rect, LINE)
        y += row_h

    slide_footer(slide, 16, total)


def slide_frontend(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 07", "Frontend overview")

    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Stack",
        [
            [{"text": "frontend/ · Vite + React + TypeScript",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "  ·  Vite 6.3 dev server (port 5173)", "size": 12, "color": INK}],
            [{"text": "  ·  React 18 + TypeScript", "size": 12, "color": INK}],
            [{"text": "  ·  Tailwind CSS 4 + Radix UI primitives", "size": 12, "color": INK}],
            [{"text": "  ·  React Router · React Hook Form", "size": 12, "color": INK}],
            [{"text": "  ·  Recharts · Sonner toasts · Motion", "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "vite.config.ts proxies /api and /health to the FastAPI service on 127.0.0.1:8001 during development.",
              "size": 11.5, "color": MUTED, "italic": True}],
        ],
        accent=NAVY,
    )

    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "User flow",
        [
            [{"text": "src/app/App.tsx · lib/api.ts · components/",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "1.  Upload", "size": 12, "bold": True, "color": INK}],
            [{"text": "Pick a file or paste a JSON document; choose target language(s); optional PDF tuning flags.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "2.  Submit", "size": 12, "bold": True, "color": INK}],
            [{"text": "POST /api/jobs (multipart) or POST /api/translate/json (synchronous).",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "3.  Poll", "size": 12, "bold": True, "color": INK}],
            [{"text": "GET /api/jobs/{id} every few seconds until status = completed or failed.",
              "size": 12, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "4.  Download", "size": 12, "bold": True, "color": INK}],
            [{"text": "GET /api/jobs/{id}/download streams the rebuilt file or zipped tree.",
              "size": 12, "color": INK}],
        ],
        accent=NAVY,
    )

    slide_footer(slide, 17, total)


def slide_ops(prs, total):
    slide = add_blank_slide(prs)
    slide_header(slide, "Section 08", "Performance · environment · operations")

    # left card — env vars
    add_card(
        slide, MARGIN_X, Inches(1.6), Inches(6.05), Inches(5.3),
        "Environment variables",
        [
            [{"text": "Read at startup of the backend / CLI",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "BHASHINI_IIITH_ONEMT_DIR", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO}],
            [{"text": "Override the location of the IIITH onemtbig weights.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "BHASHINI_DEVICE", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO}],
            [{"text": "cpu (default) or cuda — selects the CTranslate2 device.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "BHASHINI_BEAM_SIZE", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO}],
            [{"text": "Decode beam width (default 5). Set 1 for faster, lower-quality CPU runs.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "BHASHINI_CORS_ORIGINS", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO}],
            [{"text": "Comma-separated origins allowed by the FastAPI CORS middleware.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "PYTHONPATH", "size": 12, "bold": True, "color": NAVY, "font": FONT_MONO}],
            [{"text": "Must include backend/ when running uvicorn or the CLI directly. scripts/dev.sh sets this for you.",
              "size": 11.5, "color": INK}],
        ],
        accent=NAVY,
    )

    # right card — latency notes
    add_card(
        slide, Inches(6.7), Inches(1.6), Inches(6.05), Inches(5.3),
        "Latency and throughput",
        [
            [{"text": "Observed behaviour on CPU and GPU",
              "size": 10.5, "color": MUTED, "font": FONT_MONO}],
            [{"text": "", "size": 4}],
            [{"text": "First call pays model load", "size": 12, "bold": True, "color": INK}],
            [{"text": "The CTranslate2 model.bin is several hundred megabytes; first translation in a process is slow.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Cache is a force multiplier", "size": 12, "bold": True, "color": INK}],
            [{"text": "translate_directory benefits the most: button labels, headings, and repeated copy translate once per language.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "GPU recommended for interactive use", "size": 12, "bold": True, "color": INK}],
            [{"text": "CPU works for small files and the API but large PDFs or many segments are best served on GPU.",
              "size": 11.5, "color": INK}],
            [{"text": "", "size": 4}],
            [{"text": "Beam width trade-off", "size": 12, "bold": True, "color": INK}],
            [{"text": "Beam 5 gives the cleanest output; beam 1 is roughly 3 – 5× faster on CPU at a small quality cost.",
              "size": 11.5, "color": INK}],
        ],
        accent=NAVY,
    )

    slide_footer(slide, 18, total)


def slide_closing(prs):
    slide = add_blank_slide(prs)
    band = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.32), SLIDE_H
    )
    set_solid(band, NAVY)

    add_text_box(
        slide, Inches(0.9), Inches(2.4), Inches(11), Inches(0.5),
        "SUMMARY",
        font_size=12, bold=True, color=NAVY,
    )
    add_text_box(
        slide, Inches(0.9), Inches(2.85), Inches(11.5), Inches(1.2),
        "One pipeline. Many formats. Indian languages, end-to-end.",
        font_size=28, bold=True, color=INK,
    )
    rule = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(3.85), Inches(1.5), Emu(15000)
    )
    set_solid(rule, NAVY)
    add_text_box(
        slide, Inches(0.9), Inches(4.05), Inches(11.5), Inches(2.0),
        "Each format driver focuses only on isolating user-visible content;\n"
        "the shared NMT core and the rebuild step do the rest. The result is a\n"
        "single, auditable code path from upload to translated download.",
        font_size=15, color=INK,
    )

    add_text_box(
        slide, Inches(0.9), Inches(6.55), Inches(11.5), Inches(0.4),
        "Reference documents",
        font_size=10, bold=True, color=NAVY,
    )
    add_text_box(
        slide, Inches(0.9), Inches(6.8), Inches(11.5), Inches(0.4),
        "README.md   ·   TRANSLATION_FLOW.md   ·   BACKEND_TRANSLATION_ARCHITECTURE.html",
        font_size=11, color=MUTED, font=FONT_MONO,
    )


# ============================ main ===========================================
def build(out_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    builders = [
        slide_title,
        slide_agenda,
        slide_system_overview,
        slide_repo_layout,
        slide_stack,
        slide_pipeline_overview,
        slide_entry_orchestration,
        slide_language_registry,
        slide_extract_tabular,
        slide_extract_json_html,
        slide_extract_md_txt_tex,
        slide_extract_jsx,
        slide_extract_pdf,
        slide_translator,
        slide_rebuild,
        slide_backend_api,
        slide_frontend,
        slide_ops,
        slide_closing,
    ]
    total = len(builders)
    for i, fn in enumerate(builders):
        if fn is slide_title or fn is slide_closing:
            fn(prs)
        else:
            fn(prs, total)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out_path)
    print(f"Wrote {out_path}  ({total} slides)")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    build(root / "Bhashini_Code_Pipeline_Walkthrough.pptx")
