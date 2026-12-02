---
name: openbook-exam-prep
description: Use when the user provides a textbook PDF, course slides (PPTX), or both to prepare for an open-book exam—predicting likely exam questions with exact slide/page citations and generating a minimal exam-ready "knowledge point + printed page number" index PDF.
---

# Open-Book Exam Prep (开卷考试备考助手)

Turn raw course slides (`.pptx`) and/or a textbook (`.pdf`, text or scanned) into two high-signal, ultra-clean open-book exam artifacts:
1. **Exam Question Predictions + Answer Sheet PDF** (`题目 + 答案 + 出处`)
2. **Open-Book Knowledge-Point Index PDF** (`知识点 + 书底页码`)

## Core Principles

- **Source-faithful only**: Never invent page numbers, legal articles, formulas, or facts not present in the provided slides or textbook.
- **Minimalism first**: Open-book exam sheets are used under time pressure. White background, black text, zero decorative badges, no filler cover pages, no walls of text.
- **Printed page numbers by default**: For textbooks, always detect the offset between PDF page numbers and the printed page numbers at the bottom of the book, and default to **printed book page numbers** (unless the user explicitly asks for PDF page numbers). Never clutter every line with dual page numbers.

## Workflow

### Step 1: Inspect & Extract Inputs

Handle whichever files the user provides (slides only, textbook only, or both):

1. **Slides (`.pptx`)**:
   - Extract text slide-by-slide while preserving exact 1-based slide numbers (`P.1`, `P.2`, ...).
   - Flag high-signal slides: intro hot-topic cases, slides with explicit questions (`问题：`/`请问`/`？`), worked cases with rulings/answers, and repeated topics.
2. **Textbook (`.pdf`)**:
   - Check whether the PDF has an embedded text layer or bookmarks (`pdfinfo`, `pdftotext`).
   - If scanned (no text layer), run OCR page-by-page and record both `pdf_page` and detected printed `book_page`.
   - **Calibrate page offset**: Visually verify at least 2–3 body pages to confirm `book_page = pdf_page - offset` (and check whether appendix pages keep the same offset).

### Step 2: Predict Likely Exam Questions (Interactive Feedback)

1. Identify the highest-probability exam questions based on:
   - Cases/problems placed at the beginning or end of chapters
   - Topics repeated across multiple slides or chapters
   - Explicit discussion questions, comparison tables, and statutory/formula rules
2. Present a concise numbered list in chat first (matching the user's exam format, e.g., "3 major questions" or "expanded list").
3. Let the user confirm or ask for more questions before generating the PDF.

### Step 3: Generate Minimal Answer Sheet PDF (`题目 + 答案 + 出处`)

When the user asks for answers (from slides, textbook, or both):

- **Strict 3-part layout per item** (no cover page, no table of contents, no meta-commentary blocks):
  1. **题目**: 1–3 concise sentences stating the exam question clearly.
  2. **答案**: Lead with the direct conclusion, followed by 2–3 short bullet points of reasoning/rules from the source (keep each answer ~100–200 Chinese characters or equivalent brevity).
  3. **出处**: One muted gray line citing exact source pages (e.g., `PPT出处：第25–27页` or `教材出处：第61–62页`).
- If a case slide poses a question without an answer on the same slide, answer it using the relevant rule/concept slides in the same deck or textbook and cite both pages honestly.

### Step 4: Generate Open-Book Exam Index PDF (`知识点 + 书底页码`)

When the user asks for an exam-focused table of contents / index for a textbook:

- **2-level flat structure only**: Chapter title → one-line knowledge points (no 3–4 level nested sub-numbering).
- **Strict 2-element rows**:
  - Left: Concrete, testable knowledge point name (4–16 Chinese characters; no long explanations, no parenthetical clutter, no decorative stars/tags).
  - Right: Single **printed book page number** (e.g., `P.61`), connected by a light dotted leader.
- **Prune ruthlessly**: Drop filler items ("Chapter Summary", "Intro Story", etc.) and keep only genuinely testable concepts, conditions, comparisons, formulas, procedures, and key cases—targeting **2–5 A4 pages total** so the user can locate any topic in seconds.
- Include a single unobtrusive note under the title: `页码均为书底印刷页码`.

### Step 5: Verify Before Delivery

1. Spot-check at least 3 cited page numbers against the actual rendered PDF/slide pages to ensure zero offset errors.
2. Render the generated A4 PDF pages to PNG (`pdftoppm -png -r 120`) and visually inspect them to confirm:
   - Clean CJK font rendering (no tofu/garbled glyphs)
   - Comfortable margins and line spacing for both phone and print
   - No orphaned chapter titles or mid-item awkward splits
3. Deliver the final PDF file(s) directly to the user.

## Helper Scripts

Use these scripts to extract sources and to render the two exam PDFs. They are optional when the Agent already has equivalent tools, but they keep page numbers and layout consistent.

Dependencies: `pip install python-pptx weasyprint`, plus `poppler-utils` (`pdfinfo`, `pdftotext`, `pdftoppm`). For scanned textbooks, install `rapidocr-onnxruntime` or `tesseract` (with a Chinese language pack when needed).

### `scripts/extract_ppt.py`

Extract text from each slide of a `.pptx` (text frames, tables, group shapes, and speaker notes). Page numbers are exact and 1-based.

```bash
python3 scripts/extract_ppt.py slides.pptx -o slides.json
python3 scripts/extract_ppt.py slides.pptx -o slides.txt --format text --flag-questions
```

- `--format json|text`: JSON is a structured object with `slides[].page`. Text is a readable dump.
- `--flag-questions`: in text mode, keep only high-signal slides (question marks, 案例 / 思考题 / 讨论题, etc.). JSON always includes `flag_questions` and `flag_reasons` on every slide.

### `scripts/extract_pdf.py`

Detect a text-layer vs scanned textbook, extract one record per page, and calibrate printed book page numbers.

```bash
python3 scripts/extract_pdf.py textbook.pdf -o textbook.jsonl
python3 scripts/extract_pdf.py textbook.pdf -o textbook.jsonl --offset 9 --report offset.txt
```

- Output is JSONL. Each line has `pdf_page`, `book_page`, `text`, and `ocr`.
- `--offset N` forces `book_page = pdf_page - N`. If omitted, the script estimates N from footer/header numerals and prints a calibration report to stderr (and to `--report` if given).
- `--ocr auto|off|force` (default `auto`) and `--ocr-engine auto|rapidocr|tesseract`. If OCR is required but no engine is installed, the script exits with install instructions instead of silently returning empty pages.
- `--from-page` / `--to-page` limit the range (1-based PDF pages).

**Always verify the printed-page offset** on 2–3 body pages before citing numbers in the index or answer sheet. Prefer `--offset` once the user has confirmed the printed page number.

### `scripts/render_pdf.py`

Render a minimalist white-background, black-text A4 PDF. The font stack is `Noto Sans CJK SC`, `PingFang SC`, `Microsoft YaHei`, then a generic sans-serif.

```bash
python3 scripts/render_pdf.py --mode answers -i examples/sample_answers.json -o answers.pdf
python3 scripts/render_pdf.py --mode index   -i examples/sample_index.json   -o index.pdf
```

- `--mode answers`: one block per item, strictly `题目` + `答案` + `出处`. No cover page, no table of contents, no decorative badges. See `examples/sample_answers.json`.
- `--mode index`: two-level layout only (`章` → `知识点 + 书底页码`), with dotted leaders and right-aligned page numbers. See `examples/sample_index.json`. Include a single note such as `页码均为书底印刷页码`.
