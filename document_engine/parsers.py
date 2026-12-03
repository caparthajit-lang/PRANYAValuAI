"""Financial document parsing with provenance (sheet/cell, page, row).

Each parser returns a ParseResult with extracted rows (original label, period, value, source_ref,
confidence) plus text chunks for retrieval. Values are never inferred: unparseable cells are
reported, not filled.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from config import settings
from financial_engine.taxonomy import map_label

PERIOD_PATTERNS = [
    re.compile(r"^\s*FY\s?'?(\d{2,4})\s*$", re.I),
    re.compile(r"^\s*(\d{4})\s*[-–/]\s*(\d{2,4})\s*$"),
    re.compile(r"^\s*(?:31|30)[\s\-./]*(?:mar|march|03)[a-z]*[\s\-./,]*(\d{2,4})\s*$", re.I),
    re.compile(r"^\s*(?:as\s+at|year\s+ended)\s+.*?(\d{4})\s*$", re.I),
]
_CCY = r"(?:inr|rs\.?|₹|rupees)?\s*"
UNIT_PATTERNS = [
    (re.compile(rf"in\s+{_CCY}crores?|₹\s*crores?|rs\.?\s*crores?", re.I), "crores"),
    (re.compile(rf"in\s+{_CCY}(?:lakhs?|lacs?)|₹\s*lakhs?|rs\.?\s*lakhs?", re.I), "lakhs"),
    (re.compile(rf"in\s+{_CCY}(?:millions?|mn)\b", re.I), "millions"),
    (re.compile(rf"in\s+{_CCY}thousands?|['‘’]000s?", re.I), "thousands"),
]
NUM_RE = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?\)?$")


@dataclass
class ExtractedRow:
    original_label: str
    period: str
    value: float | None
    raw_text: str
    source_ref: str
    mapped_item: str | None = None
    confidence: float = 0.0
    review_required: bool = True


@dataclass
class ParseResult:
    rows: list[ExtractedRow] = field(default_factory=list)
    chunks: list[tuple[str, str]] = field(default_factory=list)  # (page_ref, text)
    unit: str | None = None
    periods: list[str] = field(default_factory=list)
    doc_class: str = "unclassified"
    audited_status: str = "unknown"
    notes: list[str] = field(default_factory=list)


class UploadValidationError(ValueError):
    pass


# --------------------------------------------------------------------------- helpers
def normalise_period(text: str) -> str | None:
    t = str(text).strip()
    for pat in PERIOD_PATTERNS:
        m = pat.match(t)
        if m:
            year = m.groups()[-1]
            y = int(year)
            if y < 100:
                y += 2000
            if 1990 <= y <= 2100:
                return f"FY{y}"
    return None


def parse_number(text) -> float | None:
    """Parse '1,234.50', '(1,234)', '-45' -> float. Returns None for blanks / non-numeric."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text).strip().replace("₹", "").replace("Rs.", "").replace(" ", "")
    if t in ("", "-", "–", "—", "nil", "Nil", "NIL"):
        return None
    if not NUM_RE.match(t):
        return None
    neg = t.startswith("(") and t.endswith(")") or t.startswith("-")
    v = float(t.strip("()").replace(",", "").lstrip("-"))
    return -v if neg else v


def detect_unit(text: str) -> str | None:
    for pat, unit in UNIT_PATTERNS:
        if pat.search(text):
            return unit
    return None


def classify(text: str) -> tuple[str, str]:
    t = text.lower()
    if "trial balance" in t:
        cls = "trial_balance"
    elif "projection" in t or "forecast" in t or "projected" in t:
        cls = "projections"
    elif "balance sheet" in t or "profit and loss" in t or "statement of profit" in t:
        cls = "financial_statements"
    elif "loan" in t and "schedule" in t:
        cls = "debt_schedule"
    elif "shareholding" in t:
        cls = "shareholding"
    else:
        cls = "other"
    audited = "audited" if "audited" in t and "unaudited" not in t else ("unaudited" if "unaudited" in t else "unknown")
    return cls, audited


def validate_upload(filename: str, content: bytes) -> str:
    """Validate extension, size, signature and filename. Returns the lower-case extension."""
    name = Path(filename).name
    if name != filename.replace("\\", "/").split("/")[-1] or ".." in filename or not name:
        raise UploadValidationError("Unsafe file name")
    ext = Path(name).suffix.lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise UploadValidationError(f"File type {ext or '(none)'} not allowed")
    if len(content) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise UploadValidationError(f"File exceeds {settings.MAX_UPLOAD_MB} MB limit")
    if len(content) == 0:
        raise UploadValidationError("File is empty")
    sig_ok = {
        ".pdf": content[:5] == b"%PDF-",
        ".xlsx": content[:2] == b"PK",
        ".docx": content[:2] == b"PK",
        ".xls": content[:8] == bytes.fromhex("D0CF11E0A1B11AE1"),
    }.get(ext, True)
    if not sig_ok:
        raise UploadValidationError("File content does not match its extension")
    if ext == ".csv":
        try:
            content[:4096].decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise UploadValidationError("CSV is not valid UTF-8 text") from e
    return ext


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:120]
    return stem or "upload"


def _finish(res: ParseResult, user_mappings: dict[str, str] | None) -> ParseResult:
    for r in res.rows:
        key, conf = map_label(r.original_label, user_mappings)
        r.mapped_item, r.confidence = key, conf
        r.review_required = key is None or conf < 0.95 or r.value is None
    res.periods = sorted({r.period for r in res.rows})
    return res


def _table_to_rows(grid: list[list], ref_fn, res: ParseResult) -> None:
    """Generic grid parser: find header row with >=1 period, then label + values below it."""
    header_idx, period_cols = None, {}
    for i, row in enumerate(grid[:40]):
        cols = {j: normalise_period(c) for j, c in enumerate(row) if c is not None and normalise_period(str(c))}
        if cols:
            header_idx, period_cols = i, cols
            break
    if header_idx is None:
        res.notes.append("No period header row detected")
        return
    for i in range(header_idx + 1, len(grid)):
        row = grid[i]
        label = next((str(c).strip() for j, c in enumerate(row)
                      if j not in period_cols and c is not None and str(c).strip()
                      and parse_number(c) is None), None)
        if not label:
            continue
        for j, period in period_cols.items():
            raw = row[j] if j < len(row) else None
            if raw is None or str(raw).strip() == "":
                continue
            res.rows.append(ExtractedRow(label, period, parse_number(raw), str(raw), ref_fn(i, j)))


# --------------------------------------------------------------------------- format parsers
def parse_xlsx(content: bytes, filename: str) -> ParseResult:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    res = ParseResult()
    wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    all_text = []
    for ws in wb.worksheets:
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
        text = "\n".join(" | ".join(str(c) for c in r if c is not None) for r in grid)
        all_text.append(text)
        res.chunks.append((f"sheet:{ws.title}", text[:20000]))
        _table_to_rows(grid, lambda i, j, t=ws.title: f"{filename}!{t}!{get_column_letter(j + 1)}{i + 1}", res)
    joined = "\n".join(all_text)
    res.unit = detect_unit(joined)
    res.doc_class, res.audited_status = classify(joined)
    return res


def parse_csv(content: bytes, filename: str) -> ParseResult:
    res = ParseResult()
    text = content.decode("utf-8-sig")
    grid = [list(r) for r in csv.reader(io.StringIO(text))]
    res.chunks.append(("csv", text[:20000]))
    res.unit = detect_unit(text)
    res.doc_class, res.audited_status = classify(text)
    header = [c.strip().lower() for c in grid[0]] if grid else []
    if {"debit", "credit"} <= set(header):
        _parse_trial_balance(grid, header, filename, res)
    else:
        _table_to_rows(grid, lambda i, j: f"{filename}!row{i + 1}!col{j + 1}", res)
    return res


def _parse_trial_balance(grid: list[list], header: list[str], filename: str, res: ParseResult) -> None:
    """Trial balance: Ledger, Group, Debit, Credit [, Period]. Aggregates ledgers by group label."""
    res.doc_class = "trial_balance"
    gi = header.index("group") if "group" in header else 0
    di, ci = header.index("debit"), header.index("credit")
    pi = header.index("period") if "period" in header else None
    groups: dict[tuple[str, str], tuple[float, list[int]]] = {}
    for i, row in enumerate(grid[1:], start=2):
        if len(row) <= max(di, ci):
            continue
        dr, cr = parse_number(row[di]) or 0.0, parse_number(row[ci]) or 0.0
        period = normalise_period(row[pi]) if pi is not None else None
        period = period or "TB"
        key = (row[gi].strip(), period)
        tot, lines = groups.get(key, (0.0, []))
        groups[key] = (tot + abs(dr - cr), lines + [i])
    for (grp, period), (tot, lines) in groups.items():
        ref = f"{filename}!rows{lines[0]}-{lines[-1]}" if len(lines) > 1 else f"{filename}!row{lines[0]}"
        res.rows.append(ExtractedRow(grp, period, round(tot, 2), f"{tot:.2f} (sum of {len(lines)} ledgers)", ref))
    res.notes.append("Trial balance aggregated by group; ledger balances shown as absolute values")


def parse_pdf(content: bytes, filename: str) -> ParseResult:
    from pypdf import PdfReader

    res = ParseResult()
    reader = PdfReader(io.BytesIO(content))
    all_text = []
    periods_on_page: list[str] = []
    for pno, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        all_text.append(text)
        if text.strip():
            res.chunks.append((f"page {pno}", text))
        for line in text.splitlines():
            tokens = line.split()
            found = [normalise_period(t) for t in tokens]
            if sum(1 for f in found if f) >= 2:
                periods_on_page = [f for f in found if f]
                continue
            nums = []
            while tokens and (NUM_RE.match(tokens[-1].replace("₹", "")) or tokens[-1] in ("-", "–")):
                nums.insert(0, tokens.pop())
            label = " ".join(tokens).strip(" .:")
            if not label or not nums or not periods_on_page:
                continue
            if len(nums) > len(periods_on_page):
                nums = nums[-len(periods_on_page):]
            for period, raw in zip(periods_on_page[-len(nums):], nums):
                res.rows.append(ExtractedRow(label, period, parse_number(raw), raw, f"{filename}!page {pno}"))
    joined = "\n".join(all_text)
    if not joined.strip():
        res.notes.append(_ocr_note())
    res.unit = detect_unit(joined)
    res.doc_class, res.audited_status = classify(joined)
    return res


def _ocr_note() -> str:
    try:
        import pytesseract  # noqa: F401  (optional dependency)
        return "Scanned PDF detected – OCR engine available; run OCR extraction (future extension) or enter manually"
    except ImportError:
        return ("Scanned/image PDF detected – no text layer. OCR (Tesseract) is not installed; "
                "install Tesseract + pytesseract or enter values manually with source reference")


def parse_docx(content: bytes, filename: str) -> ParseResult:
    from docx import Document

    res = ParseResult()
    doc = Document(io.BytesIO(content))
    paras = "\n".join(p.text for p in doc.paragraphs)
    res.chunks.append(("body", paras[:20000]))
    texts = [paras]
    for ti, table in enumerate(doc.tables, start=1):
        grid = [[c.text for c in row.cells] for row in table.rows]
        texts.append("\n".join(" | ".join(r) for r in grid))
        _table_to_rows(grid, lambda i, j, t=ti: f"{filename}!table{t}!r{i + 1}c{j + 1}", res)
    joined = "\n".join(texts)
    res.unit = detect_unit(joined)
    res.doc_class, res.audited_status = classify(joined)
    return res


def parse_document(filename: str, content: bytes, user_mappings: dict[str, str] | None = None) -> ParseResult:
    ext = validate_upload(filename, content)
    parser = {".xlsx": parse_xlsx, ".csv": parse_csv, ".pdf": parse_pdf, ".docx": parse_docx}.get(ext)
    if parser is None:
        res = ParseResult(notes=[f"{ext} files are stored but not auto-parsed; convert to XLSX or enter manually"])
        return res
    return _finish(parser(content, filename), user_mappings)
