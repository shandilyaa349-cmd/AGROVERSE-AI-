"""Render the repository's production roadmap as a linked, paginated PDF.

Run with backend/.venv/Scripts/python.exe scripts/generate_production_roadmap.py.
"""
from pathlib import Path
import html
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import KeepInFrame, Paragraph

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "AGROVERSE_PRODUCTION_ROADMAP.md"
OUTPUT = SOURCE.with_suffix(".pdf")
GREEN = colors.HexColor("#174B36")
INK = colors.HexColor("#193329")
MUTED = colors.HexColor("#50645A")
IVORY = colors.HexColor("#F6F4EC")
LINE = colors.HexColor("#D9DFD4")
GOLD = colors.HexColor("#A46A21")


def fonts():
    directory = Path("C:/Windows/Fonts")
    regular, bold = directory / "segoeui.ttf", directory / "segoeuib.ttf"
    if regular.exists() and bold.exists():
        pdfmetrics.registerFont(TTFont("RoadRegular", str(regular)))
        pdfmetrics.registerFont(TTFont("RoadBold", str(bold)))
        pdfmetrics.registerFontFamily("RoadRegular", normal="RoadRegular", bold="RoadBold")
        return "RoadRegular", "RoadBold"
    return "Helvetica", "Helvetica-Bold"


REGULAR, BOLD = fonts()


def inline(text):
    tokens = re.split(r"(\[[^\]]+\]\(https?://[^)\s]+\)|\*\*[^*]+\*\*)", text)
    output = []
    for token in tokens:
        link = re.fullmatch(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", token)
        if link:
            label, url = link.groups()
            output.append('<link href="' + html.escape(url, quote=True) + '" color="#176344"><u>' + html.escape(label) + '</u></link>')
        elif token.startswith("**") and token.endswith("**"):
            output.append("<b>" + html.escape(token[2:-2]) + "</b>")
        else:
            output.append(html.escape(token))
    return "".join(output)


def styles():
    base = dict(fontName=REGULAR, textColor=INK, splitLongWords=True)
    return {
        "title": ParagraphStyle("title", **{**base, "fontName": BOLD}, fontSize=25, leading=31, spaceAfter=11),
        "sub": ParagraphStyle("sub", **{**base, "fontName": BOLD, "textColor": GREEN}, fontSize=13, leading=18, spaceBefore=10, spaceAfter=5),
        "body": ParagraphStyle("body", **base, fontSize=10.5, leading=15.4, spaceAfter=7),
        "bullet": ParagraphStyle("bullet", **base, fontSize=10.3, leading=15, leftIndent=13, firstLineIndent=0, bulletIndent=1, spaceAfter=6),
    }


def content(section, sheet):
    flow = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            flow.append(Paragraph(inline(line[2:]), sheet["title"]))
        elif line.startswith("## "):
            flow.append(Paragraph(inline(line[3:]), sheet["sub"]))
        elif line.startswith("- "):
            flow.append(Paragraph(inline(line[2:]), sheet["bullet"], bulletText="•"))
        else:
            flow.append(Paragraph(inline(line), sheet["body"]))
    return flow


def main():
    sections = re.split(r"\n\s*<!-- pagebreak -->\s*\n", SOURCE.read_text(encoding="utf-8-sig"))
    sheet = styles()
    pdf = canvas.Canvas(str(OUTPUT), pagesize=A4, pageCompression=1)
    pdf.setTitle("AGROVERSE AI Production Readiness Roadmap")
    pdf.setAuthor("AGROVERSE AI Engineering")
    width, height = A4
    for index, section in enumerate(sections, 1):
        pdf.setFillColor(IVORY)
        pdf.rect(0, 0, width, height, fill=1, stroke=0)
        pdf.setFillColor(GREEN)
        pdf.rect(0, height - 42, width, 42, fill=1, stroke=0)
        pdf.setFont(BOLD, 10)
        pdf.setFillColor(colors.white)
        pdf.drawString(45, height - 26, "AGROVERSE AI")
        pdf.setFont(REGULAR, 9)
        pdf.drawRightString(width - 45, height - 26, "ENGINEERING  /  RELEASE ROADMAP")
        pdf.setStrokeColor(LINE)
        pdf.line(45, 38, width - 45, 38)
        pdf.setFillColor(MUTED)
        pdf.setFont(REGULAR, 8)
        pdf.drawString(45, 23, "22 DEC 2026  ·  INTERNAL PLANNING")
        pdf.drawRightString(width - 45, 23, f"{index:02d} / {len(sections):02d}")
        frame_width, frame_height = width - 90, height - 112
        frame = KeepInFrame(frame_width, frame_height, content(section, sheet), mode="shrink", hAlign="LEFT", vAlign="TOP")
        _, used_height = frame.wrapOn(pdf, frame_width, frame_height)
        frame.drawOn(pdf, 45, height - 59 - used_height)
        pdf.showPage()
    pdf.save()
    print(f"Created {OUTPUT} ({len(sections)} pages)")


if __name__ == "__main__":
    main()
