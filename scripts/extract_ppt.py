#!/usr/bin/env python3
"""Extract per-slide text from a PowerPoint (.pptx) file.

Preserves exact 1-based slide numbers and optionally flags high-signal
slides (questions, cases, discussion prompts).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
except ImportError:  # pragma: no cover
    print(
        "Missing dependency: python-pptx\n"
        "Install with:  pip install python-pptx",
        file=sys.stderr,
    )
    sys.exit(2)


# Keywords / patterns that usually mark exam-relevant slides.
FLAG_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("question_mark", re.compile(r"[？?]")),
    ("explicit_question", re.compile(r"(?:问题|请问|思考题|讨论题|复习题|练习题)\s*[：:]?")),
    ("case", re.compile(r"(?:案例|案情|判例|case\s*study)", re.I)),
    ("discussion", re.compile(r"(?:讨论一下|请分析|请判断|如何认定|是否违法|是否合法)", re.I)),
]


def iter_shapes(shapes: Any):
    """Yield shapes, recursing into group shapes."""
    for shape in shapes:
        shape_type = getattr(shape, "shape_type", None)
        if shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(shape.shapes)
        else:
            yield shape


def shape_text(shape: Any) -> list[str]:
    """Collect visible text from a shape (text frame or table)."""
    chunks: list[str] = []
    if getattr(shape, "has_table", False):
        table = shape.table
        for row in table.rows:
            cells = []
            for cell in row.cells:
                cell_text = (cell.text or "").strip()
                if cell_text:
                    cells.append(re.sub(r"\s+", " ", cell_text))
            if cells:
                chunks.append("\t".join(cells))
        return chunks
    if getattr(shape, "has_text_frame", False):
        text = (shape.text_frame.text or "").strip()
        if text:
            chunks.append(text)
    return chunks


def notes_text(slide: Any) -> str:
    if not getattr(slide, "has_notes_slide", False):
        return ""
    notes = slide.notes_slide
    frame = getattr(notes, "notes_text_frame", None)
    if frame is None:
        return ""
    return (frame.text or "").strip()


def flag_reasons(text: str) -> list[str]:
    reasons: list[str] = []
    for name, pattern in FLAG_RULES:
        if pattern.search(text) and name not in reasons:
            reasons.append(name)
    return reasons


def extract_presentation(path: Path) -> dict[str, Any]:
    prs = Presentation(str(path))
    slides_out: list[dict[str, Any]] = []
    for index, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        for shape in iter_shapes(slide.shapes):
            parts.extend(shape_text(shape))
        body = "\n".join(p for p in parts if p).strip()
        notes = notes_text(slide)
        combined = body if not notes else f"{body}\n{notes}"
        reasons = flag_reasons(combined)
        slides_out.append(
            {
                "page": index,
                "text": body,
                "notes": notes,
                "flag_questions": bool(reasons),
                "flag_reasons": reasons,
            }
        )
    return {
        "source": str(path),
        "slide_count": len(slides_out),
        "slides": slides_out,
    }


def render_text(data: dict[str, Any], only_flagged: bool = False) -> str:
    lines: list[str] = [
        f"Source: {data['source']}",
        f"Slides: {data['slide_count']}",
        "",
    ]
    for slide in data["slides"]:
        if only_flagged and not slide["flag_questions"]:
            continue
        header = f"===== SLIDE {slide['page']} ====="
        if slide["flag_questions"]:
            header += f"  [FLAG: {', '.join(slide['flag_reasons'])}]"
        lines.append(header)
        lines.append(slide["text"] or "(no text)")
        if slide["notes"]:
            lines.append("----- NOTES -----")
            lines.append(slide["notes"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="extract_ppt.py",
        description="Extract per-slide text from a .pptx file, preserving 1-based page numbers.",
    )
    parser.add_argument("input", type=Path, help="Path to a .pptx file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output path. Defaults to stdout. Use .json to write JSON.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "text"),
        default=None,
        help="Output format. Default: json if --output ends with .json, otherwise text for stdout / other files.",
    )
    parser.add_argument(
        "--flag-questions",
        action="store_true",
        help="When writing text, only keep high-signal slides (questions / cases / discussion prompts). "
        "JSON always includes flag_questions and flag_reasons on every slide.",
    )
    return parser.parse_args(argv)


def resolve_format(args: argparse.Namespace) -> str:
    if args.format:
        return args.format
    if args.output and args.output.suffix.lower() == ".json":
        return "json"
    return "text" if args.output is None else "json"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.input.exists():
        print(f"File not found: {args.input}", file=sys.stderr)
        return 1
    if args.input.suffix.lower() != ".pptx":
        print(
            "Only .pptx is supported. Convert legacy .ppt to .pptx first.",
            file=sys.stderr,
        )
        return 1

    data = extract_presentation(args.input)
    fmt = resolve_format(args)
    if fmt == "json":
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    else:
        payload = render_text(data, only_flagged=args.flag_questions)

    flagged = sum(1 for s in data["slides"] if s["flag_questions"])
    print(
        f"Extracted {data['slide_count']} slides "
        f"({flagged} flagged as high-signal) from {args.input}",
        file=sys.stderr,
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
