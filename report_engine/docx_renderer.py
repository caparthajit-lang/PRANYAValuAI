"""Render report blocks to an editable DOCX (styles, header/footer, page numbers, TOC field)."""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

NAVY = RGBColor(0x1F, 0x4E, 0x79)


def _field(paragraph, instr: str, placeholder: str = "") -> None:
    run = paragraph.add_run()
    for tag, attrs in (("w:fldChar", {"w:fldCharType": "begin"}), ("w:instrText", None),
                       ("w:fldChar", {"w:fldCharType": "separate"})):
        el = OxmlElement(tag)
        if attrs:
            for k, v in attrs.items():
                el.set(qn(k), v)
        else:
            el.set(qn("xml:space"), "preserve")
            el.text = instr
        run._r.append(el)
    paragraph.add_run(placeholder)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    paragraph.add_run()._r.append(end)


def _shade(cell, hex_color: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def render_docx(blocks: list[dict], path: Path, header_text: str, status: str) -> Path:
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    styles = doc.styles
    styles["Normal"].font.name = "Calibri"
    styles["Normal"].font.size = Pt(10)
    for lvl, size in ((1, 14), (2, 12)):
        st = styles[f"Heading {lvl}"]
        st.font.size = Pt(size)
        st.font.color.rgb = NAVY
    hp = sec.header.paragraphs[0]
    hp.text = f"{header_text}    |    {status}"
    hp.runs[0].font.size = Pt(8)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.add_run("Page ").font.size = Pt(8)
    _field(fp, "PAGE", "1")

    for b in blocks:
        t = b["type"]
        if t == "title":
            para = doc.add_paragraph()
            r = para.add_run(b["text"])
            r.bold, r.font.size, r.font.color.rgb = True, Pt(22), NAVY
            para.paragraph_format.space_before = Pt(60)
        elif t == "subtitle":
            r = doc.add_paragraph().add_run(b["text"])
            r.font.size = Pt(16)
        elif t == "heading":
            doc.add_heading(b["text"], level=b["level"])
        elif t == "para":
            para = doc.add_paragraph()
            run = para.add_run(b["text"])
            if b.get("style") == "note":
                run.italic, run.font.size = True, Pt(8.5)
            elif b.get("style") == "warning":
                run.bold, run.font.color.rgb = True, RGBColor(0xB0, 0x3A, 0x2E)
        elif t == "bullets":
            for it in b["items"]:
                doc.add_paragraph(it, style="List Bullet")
        elif t == "table":
            if b.get("title"):
                cap = doc.add_paragraph()
                cr = cap.add_run(b["title"])
                cr.bold, cr.font.size = True, Pt(9.5)
            cols = b["columns"]
            tbl = doc.add_table(rows=1, cols=len(cols))
            tbl.style = "Table Grid"
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for i, ctext in enumerate(cols):
                cell = tbl.rows[0].cells[i]
                cell.text = str(ctext)
                _shade(cell, "1F4E79")
                for r in cell.paragraphs[0].runs:
                    r.bold, r.font.size, r.font.color.rgb = True, Pt(8.5), RGBColor(0xFF, 0xFF, 0xFF)
            for row in b["rows"]:
                cells = tbl.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = str(v)
                    para = cells[i].paragraphs[0]
                    if i >= b.get("numeric_from", 1):
                        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    for r in para.runs:
                        r.font.size = Pt(8.5)
            doc.add_paragraph()
        elif t == "image":
            if Path(b["path"]).exists():
                doc.add_picture(b["path"], width=Cm(16))
                cap = doc.add_paragraph(b.get("caption", ""))
                cap.runs[0].italic = True
        elif t == "pagebreak":
            doc.add_page_break()
        elif t == "toc":
            doc.add_heading("Contents", level=1)
            para = doc.add_paragraph()
            _field(para, 'TOC \\o "1-2" \\h \\z \\u',
                   "Right-click and choose 'Update field' to build the table of contents.")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def docx_text(path: Path) -> str:
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "\n".join(parts)
