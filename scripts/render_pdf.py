#!/usr/bin/env python3
"""Render a minimalist A4 PDF from a JSON answer sheet or knowledge-point index."""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

try:
    from weasyprint import HTML
except ImportError:  # pragma: no cover
    print(
        "Missing dependency: weasyprint\n"
        "Install with:  pip install weasyprint",
        file=sys.stderr,
    )
    sys.exit(2)


FONT_STACK = (
    '"Noto Sans CJK SC", "Noto Sans CJK SC Regular", "Source Han Sans SC", '
    '"PingFang SC", "Microsoft YaHei", "WenQuanYi Micro Hei", sans-serif'
)

CSS = f"""
@page {{
  size: A4;
  margin: 16mm 16mm 18mm 16mm;
}}
html, body {{
  background: #ffffff;
  color: #111111;
  font-family: {FONT_STACK};
  font-size: 11.5pt;
  line-height: 1.55;
  margin: 0;
  padding: 0;
}}
h1 {{
  font-size: 16pt;
  font-weight: 700;
  text-align: center;
  margin: 0 0 6pt 0;
  letter-spacing: 0.02em;
}}
.page-note {{
  text-align: center;
  color: #555555;
  font-size: 9.5pt;
  margin: 0 0 16pt 0;
}}
.item {{
  margin: 0 0 16pt 0;
  page-break-inside: avoid;
}}
.field {{
  margin: 0 0 4pt 0;
}}
.field .label {{
  font-weight: 700;
}}
.field .body {{
  white-space: pre-wrap;
}}
.field ul {{
  margin: 2pt 0 0 1.2em;
  padding: 0;
}}
.field li {{
  margin: 0 0 2pt 0;
}}
.source {{
  color: #555555;
  font-size: 9.5pt;
  margin-top: 4pt;
}}
h2.chapter {{
  font-size: 12.5pt;
  font-weight: 700;
  margin: 16pt 0 6pt 0;
  page-break-after: avoid;
}}
h2.chapter:first-of-type {{
  margin-top: 4pt;
}}
.row {{
  display: table;
  width: 100%;
  table-layout: auto;
  margin: 0 0 2.5pt 0;
  page-break-inside: avoid;
}}
.row .topic,
.row .dots,
.row .page {{
  display: table-cell;
  vertical-align: bottom;
}}
.row .topic {{
  white-space: nowrap;
  width: 1%;
  padding-right: 0.35em;
}}
.row .dots {{
  border-bottom: 1px dotted #777777;
  width: 98%;
  height: 0.85em;
}}
.row .page {{
  white-space: nowrap;
  width: 1%;
  padding-left: 0.35em;
  text-align: right;
  font-variant-numeric: tabular-nums;
}}
"""


def escape(text: Any) -> str:
    return html.escape("" if text is None else str(text), quote=True)


def load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"Expected a JSON object in {path}")
    return data


def normalize_answer(answer: Any) -> tuple[str | None, list[str]]:
    """Return (leading paragraph or None, bullet points)."""
    if answer is None:
        return None, []
    if isinstance(answer, list):
        bullets = [str(item).strip() for item in answer if str(item).strip()]
        return None, bullets
    if isinstance(answer, dict):
        conclusion = answer.get("conclusion") or answer.get("lead") or ""
        points = answer.get("points") or answer.get("bullets") or []
        if isinstance(points, str):
            points = [points]
        return (str(conclusion).strip() or None, [str(p).strip() for p in points if str(p).strip()])
    text = str(answer).strip()
    if not text:
        return None, []
    lines = [ln.rstrip() for ln in text.splitlines()]
    bullets: list[str] = []
    paragraphs: list[str] = []
    for ln in lines:
        stripped = ln.strip()
        if stripped.startswith(("- ", "• ", "· ")):
            bullets.append(stripped[2:].strip())
        elif stripped:
            paragraphs.append(stripped)
    return ("\n".join(paragraphs) or None, bullets)


def render_answer_body(answer: Any) -> str:
    lead, bullets = normalize_answer(answer)
    parts: list[str] = []
    if lead:
        parts.append(f'<div class="body">{escape(lead)}</div>')
    if bullets:
        items = "".join(f"<li>{escape(item)}</li>" for item in bullets)
        parts.append(f"<ul>{items}</ul>")
    return "".join(parts) or '<div class="body"></div>'


def html_answers(data: dict[str, Any]) -> str:
    title = escape(data.get("title") or "开卷考试答题单")
    items = data.get("items") or data.get("questions") or []
    if not items:
        raise SystemExit("answers JSON must contain a non-empty 'items' array")
    blocks = [f"<h1>{title}</h1>"]
    for raw in items:
        if not isinstance(raw, dict):
            raise SystemExit("Each answers item must be an object with question / answer / source")
        question = escape(raw.get("question") or raw.get("title") or "")
        source = escape(raw.get("source") or raw.get("citation") or "")
        answer_html = render_answer_body(raw.get("answer"))
        blocks.append(
            '<section class="item">'
            f'<div class="field"><span class="label">题目：</span><span class="body">{question}</span></div>'
            f'<div class="field"><span class="label">答案：</span>{answer_html}</div>'
            f'<div class="source">出处：{source}</div>'
            "</section>"
        )
    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{title}</title><style>{CSS}</style></head><body>"
        + "".join(blocks)
        + "</body></html>"
    )


def format_page(value: Any) -> str:
    text = str(value).strip()
    if not text:
        return ""
    if text.lower().startswith("p."):
        return text
    return f"P.{text}"


def html_index(data: dict[str, Any]) -> str:
    title = escape(data.get("title") or "开卷考试考点目录")
    note = escape(data.get("page_note") or "页码均为书底印刷页码")
    chapters = data.get("chapters") or []
    if not chapters:
        raise SystemExit("index JSON must contain a non-empty 'chapters' array")
    blocks = [f"<h1>{title}</h1>", f'<div class="page-note">{note}</div>']
    for chapter in chapters:
        if not isinstance(chapter, dict):
            raise SystemExit("Each chapter must be an object with title / items")
        blocks.append(f'<h2 class="chapter">{escape(chapter.get("title") or "")}</h2>')
        for item in chapter.get("items") or []:
            if isinstance(item, dict):
                topic = item.get("topic") or item.get("name") or ""
                page = format_page(item.get("page") or item.get("book_page") or "")
            else:
                raise SystemExit("Each index item must be an object: {\"topic\": \"...\", \"page\": 12}")
            blocks.append(
                '<div class="row">'
                f'<span class="topic">{escape(topic)}</span>'
                '<span class="dots"></span>'
                f'<span class="page">{escape(page)}</span>'
                "</div>"
            )
    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{title}</title><style>{CSS}</style></head><body>"
        + "".join(blocks)
        + "</body></html>"
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="render_pdf.py",
        description="Render a minimalist white-background, black-text A4 PDF for open-book exam use.",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("answers", "index"),
        help="answers: 题目 + 答案 + 出处.  index: 章 → 知识点 + 书底页码.",
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        required=True,
        help="Input JSON file (see examples/sample_answers.json and examples/sample_index.json).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="Output PDF path.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.input.exists():
        print(f"File not found: {args.input}", file=sys.stderr)
        return 1
    data = load_json(args.input)
    html_doc = html_answers(data) if args.mode == "answers" else html_index(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html_doc, base_url=str(args.input.parent)).write_pdf(str(args.output))
    print(f"Wrote {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
