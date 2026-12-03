"""Render the same report blocks to PDF with reportlab (contents page, headers, page numbers)."""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, PageBreak, Paragraph, Spacer, Table, TableStyle
from reportlab.platypus.doctemplate import BaseDocTemplate, Frame, PageTemplate
from reportlab.platypus.tableofcontents import TableOfContents

NAVY = colors.HexColor("#1F4E79")


class _Doc(BaseDocTemplate):
    def __init__(self, path, header, status, **kw):
        super().__init__(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2.2 * cm,
                         bottomMargin=2 * cm, **kw)
        self.header, self.status = header, status
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="f")
        self.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=self._decorate)])

    def _decorate(self, canv, doc):
        canv.saveState()
        canv.setFont("Helvetica", 7.5)
        canv.drawString(2 * cm, A4[1] - 1.3 * cm, f"{self.header}  |  {self.status}")
        canv.drawCentredString(A4[0] / 2, 1.2 * cm, f"Page {doc.page}")
        if self.status != "ISSUED":
            canv.setFont("Helvetica-Bold", 50)
            canv.setFillColor(colors.Color(0.85, 0.85, 0.85, alpha=0.35))
            canv.translate(A4[0] / 2, A4[1] / 2)
            canv.rotate(45)
            canv.drawCentredString(0, 0, "DRAFT")
        canv.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name in ("H1", "H2"):
            level = 0 if flowable.style.name == "H1" else 1
            self.notify("TOCEntry", (level, flowable.getPlainText(), self.page))


def render_pdf(blocks: list[dict], path: Path, header_text: str, status: str) -> Path:
    ss = getSampleStyleSheet()
    st = {
        "title": ParagraphStyle("T", parent=ss["Title"], textColor=NAVY, fontSize=22, spaceBefore=80),
        "subtitle": ParagraphStyle("S", parent=ss["Heading2"], fontSize=15),
        "H1": ParagraphStyle("H1", parent=ss["Heading1"], fontSize=14, textColor=NAVY),
        "H2": ParagraphStyle("H2", parent=ss["Heading2"], fontSize=11.5, textColor=NAVY),
        "body": ParagraphStyle("B", parent=ss["BodyText"], fontSize=9, leading=12),
        "note": ParagraphStyle("N", parent=ss["BodyText"], fontSize=7.5, leading=10, textColor=colors.grey),
        "warning": ParagraphStyle("W", parent=ss["BodyText"], fontSize=9, textColor=colors.HexColor("#B03A2E")),
        "cell": ParagraphStyle("C", parent=ss["BodyText"], fontSize=7.2, leading=9),
        "cellr": ParagraphStyle("CR", parent=ss["BodyText"], fontSize=7.2, leading=9, alignment=TA_RIGHT),
        "cap": ParagraphStyle("CAP", parent=ss["BodyText"], fontSize=8.5, fontName="Helvetica-Bold"),
    }
    story = []
    doc = _Doc(path, header_text, status)
    for b in blocks:
        t = b["type"]
        if t in ("title", "subtitle"):
            story.append(Paragraph(escape(b["text"]), st[t]))
        elif t == "heading":
            story.append(Paragraph(escape(b["text"]), st["H1" if b["level"] == 1 else "H2"]))
        elif t == "para":
            story.append(Paragraph(escape(b["text"]), st.get(b.get("style") or "body", st["body"])))
            story.append(Spacer(1, 4))
        elif t == "bullets":
            for it in b["items"]:
                story.append(Paragraph("• " + escape(it), st["body"]))
        elif t == "table":
            if b.get("title"):
                story.append(Paragraph(escape(b["title"]), st["cap"]))
            nf = b.get("numeric_from", 1)
            data = [[Paragraph(f"<b>{escape(str(c))}</b>", st["cell"]) for c in b["columns"]]]
            for row in b["rows"]:
                data.append([Paragraph(escape(str(v)), st["cellr"] if i >= nf else st["cell"])
                             for i, v in enumerate(row)])
            ncol = len(b["columns"])
            first = 5.5 * cm if ncol > 2 else 7 * cm
            rest = (doc.width - first) / max(ncol - 1, 1)
            tbl = Table(data, colWidths=[first] + [rest] * (ncol - 1), repeatRows=1)
            tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE6F1")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9AA5B1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [tbl, Spacer(1, 8)]
        elif t == "image" and Path(b["path"]).exists():
            story += [Image(b["path"], width=16 * cm, height=16 * cm * 0.46, kind="proportional"),
                      Paragraph(escape(b.get("caption", "")), st["note"])]
        elif t == "pagebreak":
            story.append(PageBreak())
        elif t == "toc":
            story.append(Paragraph("Contents", st["H1"]))
            toc = TableOfContents()
            toc.levelStyles = [ParagraphStyle("TOC1", fontSize=9.5, leading=13),
                               ParagraphStyle("TOC2", fontSize=8.5, leftIndent=14, leading=11)]
            story.append(toc)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.multiBuild(story)
    return path
