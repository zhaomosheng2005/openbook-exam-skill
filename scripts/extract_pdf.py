#!/usr/bin/env python3
"""Extract per-page text from a textbook PDF (text-layer or scanned).

Detects text vs scanned pages, optionally runs OCR, and calibrates the
offset between PDF page numbers and printed (book-footer) page numbers.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

FOOTER_PAGE_RE = re.compile(
    r"""
    ^(?:
        [—\-–~～•·.\s]*          # leading decoration
        (?:第\s*)?                # optional 第
        (\d{1,4})                 # the page number
        (?:\s*页)?                # optional 页
        [—\-–~～•·.\s]*          # trailing decoration
    )$
    """,
    re.VERBOSE,
)
def which_or_none(name: str) -> str | None:
    return shutil.which(name)


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        check=check,
        capture_output=True,
        text=True,
    )


def require_poppler() -> None:
    missing = [name for name in ("pdfinfo", "pdftotext") if not which_or_none(name)]
    if missing:
        print(
            "Missing poppler-utils command(s): "
            + ", ".join(missing)
            + "\nInstall with:\n"
            "  macOS:   brew install poppler\n"
            "  Debian:  sudo apt install poppler-utils\n"
            "  Windows: install poppler and add it to PATH",
            file=sys.stderr,
        )
        sys.exit(2)


def pdf_page_count(path: Path) -> int:
    info = run(["pdfinfo", str(path)])
    for line in info.stdout.splitlines():
        if line.lower().startswith("pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError(f"Could not read page count from pdfinfo: {path}")


def pdftotext_page(path: Path, page: int) -> str:
    result = run(
        [
            "pdftotext",
            "-layout",
            "-enc",
            "UTF-8",
            "-f",
            str(page),
            "-l",
            str(page),
            str(path),
            "-",
        ]
    )
    return result.stdout or ""


def pypdf_page(path: Path, page: int) -> str:
    """Optional fallback if poppler is unavailable mid-run (should be rare)."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("pypdf is not installed") from exc
    reader = PdfReader(str(path))
    return reader.pages[page - 1].extract_text() or ""


def looks_empty(text: str) -> bool:
    # Ignore isolated page numbers / form-feed when judging emptiness.
    cleaned = re.sub(r"[\s\f\d]+", "", text)
    return len(cleaned) < 12


def detect_kind(texts: list[str]) -> str:
    if not texts:
        return "empty"
    empty = sum(1 for t in texts if looks_empty(t))
    ratio = empty / len(texts)
    if ratio >= 0.7:
        return "scanned"
    if empty:
        return "mixed"
    return "text"


def _valid_book_page(number: int) -> bool:
    if number < 1 or number > 2000:
        return False
    # Years in running headers/footers are not page numbers.
    if 1900 <= number <= 2099:
        return False
    return True


def footer_candidates(text: str) -> list[int]:
    """Collect plausible printed page numbers from the header/footer area.

    pdftotext -layout sometimes glues a footer numeral onto the last
    paragraph (e.g. '……评价。 1'), so a trailing isolated number on the
    last few lines is also accepted.
    """
    normalized = (text or "").replace("\f", "\n")
    lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
    pick: list[int] = []
    for idx in list(range(min(3, len(lines)))) + list(range(max(0, len(lines) - 5), len(lines))):
        if idx not in pick:
            pick.append(idx)
    window = [lines[idx] for idx in pick]
    found: list[int] = []
    for line in window:
        match = FOOTER_PAGE_RE.match(line)
        if match:
            number = int(match.group(1))
            if _valid_book_page(number):
                found.append(number)
            continue
        trail = re.search(r"(?:^|[\s　])(\d{1,4})$", line)
        if trail:
            number = int(trail.group(1))
            if _valid_book_page(number):
                found.append(number)
    return found


def estimate_offset(pages: Iterable[tuple[int, str]]) -> dict[str, Any]:
    """Estimate pdf_page - book_page from footer / header numerals."""
    votes: Counter[int] = Counter()
    evidence: list[dict[str, int]] = []
    for pdf_page, text in pages:
        for book_page in footer_candidates(text):
            # Reject numerals that cannot reasonably be a printed page number
            # for this PDF page (years, section numbers, etc.).
            offset = pdf_page - book_page
            if offset < 0 or offset > 80:
                continue
            votes[offset] += 1
            if len(evidence) < 8:
                evidence.append(
                    {
                        "pdf_page": pdf_page,
                        "book_page": book_page,
                        "offset": offset,
                    }
                )
    if not votes:
        return {
            "offset": 0,
            "confidence": 0.0,
            "matched_pages": 0,
            "mode_votes": 0,
            "evidence": [],
            "note": "No footer page numbers detected; defaulting offset to 0. Pass --offset N to set it manually.",
        }
    offset, mode_votes = votes.most_common(1)[0]
    total = sum(votes.values())
    return {
        "offset": offset,
        "confidence": round(mode_votes / total, 3),
        "matched_pages": total,
        "mode_votes": mode_votes,
        "evidence": evidence,
        "note": f"Most common offset is {offset} (PDF p.{offset + 1} → book p.1).",
    }


def ocr_install_hint() -> str:
    return (
        "This looks like a scanned PDF, but no OCR engine is available.\n"
        "Install one of the following and re-run:\n"
        "  pip install rapidocr-onnxruntime\n"
        "  # or\n"
        "  sudo apt install tesseract-ocr tesseract-ocr-chi-sim   # Debian/Ubuntu\n"
        "  brew install tesseract tesseract-lang                   # macOS\n"
        "You also need poppler (pdftoppm) to rasterize pages:\n"
        "  sudo apt install poppler-utils    # or: brew install poppler"
    )


def available_ocr_engines() -> list[str]:
    engines: list[str] = []
    try:
        import rapidocr_onnxruntime  # noqa: F401

        engines.append("rapidocr")
    except ImportError:
        pass
    if which_or_none("tesseract"):
        engines.append("tesseract")
    return engines


def pick_ocr_engine(preferred: str) -> str:
    available = available_ocr_engines()
    if preferred != "auto":
        if preferred in available:
            return preferred
        print(ocr_install_hint(), file=sys.stderr)
        if preferred == "rapidocr":
            print("Requested engine 'rapidocr' is not installed.", file=sys.stderr)
        else:
            print("Requested engine 'tesseract' is not installed.", file=sys.stderr)
        sys.exit(2)
    if not available:
        print(ocr_install_hint(), file=sys.stderr)
        sys.exit(2)
    return available[0]


def rasterize_page(pdf_path: Path, page: int, dest_dir: Path, dpi: int) -> Path:
    if not which_or_none("pdftoppm"):
        print(
            "Missing pdftoppm (poppler-utils), which is required to OCR scanned pages.\n"
            "Install with:  sudo apt install poppler-utils   or   brew install poppler",
            file=sys.stderr,
        )
        sys.exit(2)
    prefix = dest_dir / f"page-{page:04d}"
    run(
        [
            "pdftoppm",
            "-png",
            "-r",
            str(dpi),
            "-f",
            str(page),
            "-l",
            str(page),
            "-singlefile",
            str(pdf_path),
            str(prefix),
        ]
    )
    image = Path(str(prefix) + ".png")
    if not image.exists():
        # Some poppler builds omit -singlefile suffix handling.
        candidates = sorted(dest_dir.glob(f"page-{page:04d}*.png"))
        if not candidates:
            raise RuntimeError(f"pdftoppm did not produce an image for page {page}")
        image = candidates[0]
    return image


def ocr_rapidocr(image: Path) -> str:
    from rapidocr_onnxruntime import RapidOCR

    engine = getattr(ocr_rapidocr, "_engine", None)
    if engine is None:
        engine = RapidOCR()
        ocr_rapidocr._engine = engine  # type: ignore[attr-defined]
    result, _elapse = engine(str(image))
    if not result:
        return ""
    lines: list[str] = []
    for item in result:
        # RapidOCR returns [box, text, score]
        if len(item) >= 2 and item[1]:
            lines.append(str(item[1]).strip())
    return "\n".join(lines)


def ocr_tesseract(image: Path, lang: str) -> str:
    # Prefer a CJK+English language pack when present; fall back to eng.
    result = run(["tesseract", "--list-langs"], check=False)
    installed = set(result.stdout.splitlines()[1:]) if result.returncode == 0 else set()
    requested = [part for part in lang.split("+") if part]
    usable = [part for part in requested if part in installed] or (
        ["eng"] if "eng" in installed else requested
    )
    tess = run(["tesseract", str(image), "stdout", "-l", "+".join(usable)])
    return tess.stdout or ""


def ocr_page(image: Path, engine: str, lang: str) -> str:
    if engine == "rapidocr":
        return ocr_rapidocr(image)
    return ocr_tesseract(image, lang)


def extract_pages(
    path: Path,
    *,
    first: int,
    last: int,
    ocr_mode: str,
    ocr_engine: str,
    ocr_lang: str,
    dpi: int,
) -> tuple[list[dict[str, Any]], str, str | None]:
    """Return (records, kind, engine_used)."""
    texts = [pdftotext_page(path, page) for page in range(first, last + 1)]
    kind = detect_kind(texts)
    need_ocr = ocr_mode == "force" or (
        ocr_mode == "auto" and kind in {"scanned", "mixed"}
    )
    engine_used: str | None = None
    tmp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if need_ocr:
            engine_used = pick_ocr_engine(ocr_engine)
            tmp_dir = tempfile.TemporaryDirectory(prefix="extract-pdf-ocr-")
            tmp_path = Path(tmp_dir.name)
        records: list[dict[str, Any]] = []
        for i, pdf_page in enumerate(range(first, last + 1)):
            text = texts[i]
            used_ocr = False
            if need_ocr and (ocr_mode == "force" or looks_empty(text)):
                assert tmp_dir is not None and engine_used is not None
                image = rasterize_page(path, pdf_page, tmp_path, dpi)
                text = ocr_page(image, engine_used, ocr_lang)
                used_ocr = True
            records.append(
                {
                    "pdf_page": pdf_page,
                    "text": text,
                    "ocr": used_ocr,
                }
            )
        return records, kind, engine_used
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def apply_offset(records: list[dict[str, Any]], offset: int) -> None:
    for rec in records:
        book_page = rec["pdf_page"] - offset
        rec["book_page"] = book_page if book_page > 0 else None


def format_report(
    *,
    source: Path,
    kind: str,
    page_count: int,
    first: int,
    last: int,
    offset_info: dict[str, Any],
    offset_source: str,
    ocr_engine: str | None,
) -> str:
    lines = [
        f"Source: {source}",
        f"PDF type: {kind}",
        f"PDF pages: {page_count} (extracted {first}–{last})",
        f"Offset (pdf_page - book_page): {offset_info['offset']}  [{offset_source}]",
        f"Example: PDF p.{offset_info['offset'] + 1} → book p.1"
        if offset_info["offset"] >= 0
        else "Example: offset is negative; check --offset",
        f"Confidence: {offset_info['confidence']} "
        f"({offset_info['mode_votes']}/{offset_info['matched_pages']} footer hits on the chosen offset)"
        if offset_info["matched_pages"]
        else "Confidence: n/a (no footer numbers found)",
        f"Note: {offset_info['note']}",
    ]
    if ocr_engine:
        lines.append(f"OCR engine: {ocr_engine}")
    if offset_info.get("evidence"):
        lines.append("Evidence:")
        for item in offset_info["evidence"]:
            lines.append(
                f"  PDF p.{item['pdf_page']} footer {item['book_page']} → offset {item['offset']}"
            )
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="extract_pdf.py",
        description=(
            "Extract per-page text from a textbook PDF, detect scanned pages, "
            "and calibrate printed book page numbers."
        ),
    )
    parser.add_argument("input", type=Path, help="Path to a .pdf file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="JSONL output path (one object per page). Defaults to stdout.",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=None,
        metavar="N",
        help="Force offset = pdf_page - book_page (e.g. 9 means PDF p.10 is book p.1). "
        "If omitted, the offset is estimated from footer numerals.",
    )
    parser.add_argument(
        "--ocr",
        choices=("auto", "off", "force"),
        default="auto",
        help="OCR policy for scanned or nearly empty pages (default: auto).",
    )
    parser.add_argument(
        "--ocr-engine",
        choices=("auto", "rapidocr", "tesseract"),
        default="auto",
        help="OCR engine. auto prefers rapidocr-onnxruntime, then tesseract.",
    )
    parser.add_argument(
        "--ocr-lang",
        default="chi_sim+eng",
        help="Tesseract language pack (default: chi_sim+eng). Ignored by RapidOCR.",
    )
    parser.add_argument("--dpi", type=int, default=200, help="Rasterization DPI for OCR (default: 200).")
    parser.add_argument("--from-page", type=int, default=1, help="First PDF page to extract (1-based).")
    parser.add_argument("--to-page", type=int, default=None, help="Last PDF page to extract (inclusive).")
    parser.add_argument(
        "--report",
        type=Path,
        help="Write the calibration report to this path (also printed to stderr).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.input.exists():
        print(f"File not found: {args.input}", file=sys.stderr)
        return 1
    require_poppler()

    page_count = pdf_page_count(args.input)
    first = max(1, args.from_page)
    last = min(page_count, args.to_page or page_count)
    if first > last:
        print(f"Invalid page range: {first}–{last} (PDF has {page_count} pages)", file=sys.stderr)
        return 1

    records, kind, engine_used = extract_pages(
        args.input,
        first=first,
        last=last,
        ocr_mode=args.ocr,
        ocr_engine=args.ocr_engine,
        ocr_lang=args.ocr_lang,
        dpi=args.dpi,
    )

    if args.offset is not None:
        offset_info = {
            "offset": args.offset,
            "confidence": 1.0,
            "matched_pages": 0,
            "mode_votes": 0,
            "evidence": [],
            "note": "Offset supplied via --offset.",
        }
        offset_source = "manual"
    else:
        offset_info = estimate_offset((rec["pdf_page"], rec["text"]) for rec in records)
        offset_source = "auto"

    apply_offset(records, offset_info["offset"])

    report = format_report(
        source=args.input,
        kind=kind,
        page_count=page_count,
        first=first,
        last=last,
        offset_info=offset_info,
        offset_source=offset_source,
        ocr_engine=engine_used,
    )
    sys.stderr.write(report)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding="utf-8")

    lines = []
    for rec in records:
        lines.append(
            json.dumps(
                {
                    "pdf_page": rec["pdf_page"],
                    "book_page": rec["book_page"],
                    "ocr": rec["ocr"],
                    "text": rec["text"],
                },
                ensure_ascii=False,
            )
        )
    payload = "\n".join(lines) + ("\n" if lines else "")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
