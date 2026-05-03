"""Render the proof-pack markdown documents as PDFs.

Used to produce:
    customer-proof-pack/01_executive_summary.pdf
    customer-proof-pack/08_pilot_pricing.pdf

Both are generated from the canonical .md files so they stay in sync with
whatever `wattclaw proof-pack` last wrote.
"""
from __future__ import annotations

import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, Frame, ListFlowable, ListItem, PageTemplate,
    Paragraph, Preformatted, Spacer, Table, TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "customer-proof-pack"

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], fontName="Helvetica-Bold",
                    fontSize=22, leading=26, spaceAfter=12,
                    textColor=colors.HexColor("#0a3a4a"))
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontName="Helvetica-Bold",
                    fontSize=15, leading=18, spaceBefore=14, spaceAfter=6,
                    textColor=colors.HexColor("#0a3a4a"))
H3 = ParagraphStyle("H3", parent=styles["Heading3"], fontName="Helvetica-Bold",
                    fontSize=12, leading=15, spaceBefore=10, spaceAfter=4,
                    textColor=colors.HexColor("#1f2c44"))
BODY = ParagraphStyle("Body", parent=styles["BodyText"], fontName="Helvetica",
                      fontSize=10, leading=14, spaceAfter=6, alignment=TA_LEFT)
CODE = ParagraphStyle("Code", parent=styles["Code"], fontName="Courier",
                      fontSize=8.5, leading=11, leftIndent=8,
                      backColor=colors.HexColor("#f4f6f9"),
                      borderColor=colors.HexColor("#dde3ec"), borderWidth=0.5,
                      borderPadding=6, spaceAfter=8)


def _on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#5b6478"))
    canvas.drawString(0.6 * inch, 0.4 * inch,
                      "WattClaw — Customer Proof Pack")
    canvas.drawRightString(LETTER[0] - 0.6 * inch, 0.4 * inch,
                            f"Page {doc.page}")
    canvas.setStrokeColor(colors.HexColor("#dde3ec"))
    canvas.line(0.6 * inch, 0.55 * inch, LETTER[0] - 0.6 * inch, 0.55 * inch)
    canvas.restoreState()


def _inline(text: str) -> str:
    """Convert markdown inline formatting to ReportLab miniHTML."""
    text = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    return text


def _md_to_flowables(md: str) -> list:
    """Convert a small subset of Markdown to ReportLab flowables.

    Supports:
        # / ## / ### headings
        paragraphs
        - bullets
        ```fenced code blocks```
        | pipe | tables | with | header row |
    """
    out = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]

        # Fenced code
        if line.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i]); i += 1
            i += 1
            out.append(Preformatted("\n".join(buf), CODE))
            continue

        # Tables
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"\|[\s|:-]+\|", lines[i + 1]):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].startswith("|"):
                if re.match(r"\|[\s|:-]+\|", lines[i]):
                    i += 1
                    continue
                cells = [c.strip() for c in lines[i].strip("|").split("|")]
                rows.append(cells)
                i += 1
            cell_style = ParagraphStyle("Cell", parent=BODY, fontSize=9, leading=12)
            head_style = ParagraphStyle("Head", parent=cell_style,
                                         fontName="Helvetica-Bold",
                                         textColor=colors.white)
            wrapped = [
                [Paragraph(_inline(c), head_style if r == 0 else cell_style) for c in row]
                for r, row in enumerate(rows)
            ]
            ncols = max(len(r) for r in wrapped)
            usable = LETTER[0] - 1.2 * inch
            col_w = [usable / ncols] * ncols
            t = Table(wrapped, colWidths=col_w, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0a3a4a")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dde3ec")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dde3ec")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            out.append(t)
            out.append(Spacer(1, 0.1 * inch))
            continue

        # Bullets — collect contiguous group
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(ListItem(Paragraph(_inline(lines[i][2:]), BODY)))
                i += 1
            out.append(ListFlowable(items, bulletType="bullet"))
            continue

        # Headings
        if line.startswith("### "):
            out.append(Paragraph(_inline(line[4:]), H3)); i += 1; continue
        if line.startswith("## "):
            out.append(Paragraph(_inline(line[3:]), H2)); i += 1; continue
        if line.startswith("# "):
            out.append(Paragraph(_inline(line[2:]), H1)); i += 1; continue

        # Paragraph (greedy join until blank line)
        if line.strip():
            buf = [line]
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(
                ("- ", "#", "|", "```")
            ):
                buf.append(lines[i]); i += 1
            out.append(Paragraph(_inline(" ".join(buf)), BODY))
            continue

        i += 1

    return out


def md_to_pdf(md_path: Path, pdf_path: Path) -> None:
    md = md_path.read_text()
    doc = BaseDocTemplate(
        str(pdf_path), pagesize=LETTER,
        leftMargin=0.7 * inch, rightMargin=0.7 * inch,
        topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title=md_path.stem.replace("_", " ").title(),
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin,
                  doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="content", frames=[frame], onPage=_on_page)])
    doc.build(_md_to_flowables(md))
    print(f"Wrote {pdf_path}")


def build():
    md_to_pdf(PACK / "01_executive_summary.md",
              PACK / "01_executive_summary.pdf")
    md_to_pdf(PACK / "08_pilot_pricing.md",
              PACK / "08_pilot_pricing.pdf")


if __name__ == "__main__":
    build()
