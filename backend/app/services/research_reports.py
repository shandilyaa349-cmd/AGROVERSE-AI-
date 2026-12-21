"""Report templates, conservative citation checks and offline exports."""
import csv
import re
from datetime import UTC, datetime, timedelta
from html import escape
from io import BytesIO, StringIO
from urllib.parse import urlsplit
from xml.sax.saxutils import quoteattr

TEMPLATES = {
    "market": ("Agricultural Market Research", ["Executive summary", "Research objective", "Commodity and trade lane",
        "Market findings", "Trade statistics", "Compliance considerations", "Risks and limitations", "Next steps"]),
    "country": ("Country Trade Comparison", ["Executive summary", "Comparison scope", "Trade statistics",
        "Market access considerations", "Risks and limitations", "Next steps"]),
    "buyers": ("Buyer Discovery", ["Executive summary", "Sourcing objective", "Buyer findings",
        "Evidence and limitations", "Next steps"]),
    "suppliers": ("Supplier Evaluation", ["Executive summary", "Requirements", "Supplier comparison",
        "Missing information", "Next steps"]),
    "export": ("Export Opportunity Analysis", ["Executive summary", "Trade lane", "Market findings",
        "Compliance considerations", "Risks and limitations", "Next steps"]),
    "prices": ("Commodity Price Analysis", ["Executive summary", "Commodity and market", "Reported prices",
        "Data limitations", "Next steps"]),
    "rfq": ("RFQ Preparation", ["Executive summary", "Requirements", "Specifications", "Draft RFQ",
        "Missing information"]),
    "shipment": ("Shipment Summary", ["Executive summary", "Recorded milestones", "Documents",
        "Exceptions and limitations", "Next steps"]),
}


def citation_review(sections, sources):
    """Check reference integrity. This cannot establish semantic support."""
    valid = {str(s["number"]) for s in sources}
    stale = set()
    for source in sources:
        stamp = source.get("retrieved_at")
        try:
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if when.tzinfo and datetime.now(UTC) - when > timedelta(days=365):
                stale.add(str(source["number"]))
        except (AttributeError, TypeError, ValueError):
            pass
    results = []
    for section in sections:
        refs = set(re.findall(r"\[(\d+)\]", section["body"]))
        results.append({"section_id": section["id"], "unknown": sorted(refs - valid),
            "needs_review": bool(section["body"].strip() and (section.get("edited") or not refs or refs & stale)),
            "has_references": bool(refs & valid), "stale_sources": sorted(refs & stale)})
    return results


def markdown_report(report):
    lines = ["# " + report.title, "", "AGROVERSE AI · " + report.status,
             "Created: " + report.created_at.isoformat(), "Version: " + str(report.version), ""]
    for section in report.sections:
        lines.extend(["## " + section["title"], "", section["body"], ""])
    lines.extend(["## Sources and references", ""])
    for s in report.sources:
        lines.append(f"[{s['number']}] {s.get('title', 'Source')} | {s.get('url') or 'Private record'}"
                     f" | Retrieved: {s.get('retrieved_at') or 'Unknown'}"
                     f" | Published: {s.get('published_at') or 'Unknown'}")
    if not report.sources:
        lines.append("No supporting sources recorded.")
    lines.extend(["", "Edited claims require human evidence review."])
    return "\n".join(lines)


def csv_report(report):
    """Export Markdown tables with spreadsheet formula protection."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    count = 0
    def safe(value):
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value
    for section in report.sections:
        rows = []
        for line in section["body"].splitlines():
            if "|" in line:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if cells and not all(re.fullmatch(r":?-+:?", c or " ") for c in cells):
                    rows.append(cells)
        if rows:
            writer.writerow([safe(section["title"])])
            writer.writerows([[safe(c) for c in row] for row in rows])
            writer.writerow([])
            count += 1
    if not count:
        raise ValueError("This report has no structured tables to export.")
    writer.writerow(["Source", "Title", "URL", "Retrieved"])
    for s in report.sources:
        writer.writerow([safe(str(s.get(k) or "")) for k in ("number", "title", "url", "retrieved_at")])
    return output.getvalue()


def pdf_report(report):
    """Render text only. No URLs or images are fetched during export."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=20*mm, leftMargin=20*mm,
                            topMargin=23*mm, bottomMargin=22*mm, title=report.title, author="AGROVERSE AI")
    styles = getSampleStyleSheet()
    body = ParagraphStyle("ReportBody", parent=styles["BodyText"], fontSize=10, leading=15,
                          splitLongWords=True, spaceAfter=5)
    def external_url(value):
        try:
            parsed = urlsplit(value or "")
            return value if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username and not parsed.password else None
        except ValueError:
            return None

    source_urls = {str(s["number"]): external_url(s.get("url")) for s in report.sources}

    def markup(line):
        safe = escape(line)
        return re.sub(r"\[(\d+)\]", lambda m: (
            f'<link href={quoteattr(source_urls[m[1]])} color="#254b35">{m[0]}</link>'
            if source_urls.get(m[1]) else m[0]), safe)

    def cells(line):
        return [c.strip() for c in line.strip().strip("|").split("|")]

    story = [Paragraph(escape(report.title), styles["Title"]),
             Paragraph(escape(f"Created {report.created_at.date()} · Version {report.version} · {report.status}"), body)]
    for section in report.sections:
        story.append(Paragraph(escape(section["title"]), styles["Heading2"]))
        lines = section["body"].splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line and "|" in line and i+1 < len(lines) and re.fullmatch(r"[\s|:-]+", lines[i+1]):
                header = cells(line)
                rows = []
                i += 2
                while i < len(lines) and "|" in lines[i]:
                    rows.append(cells(lines[i]))
                    i += 1
                if len(header) <= 4:
                    data = [[Paragraph(markup(c), body) for c in header]]
                    for row in rows:
                        data.append([Paragraph(markup(c), body) for c in (row + [""] * len(header))[:len(header)]])
                    table = LongTable(data, colWidths=[doc.width / len(header)] * len(header),
                                      repeatRows=1, splitInRow=1, hAlign="LEFT")
                    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce9d8")),
                        ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#cdd2c5")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                    story.append(table)
                else:
                    # Wide comparison tables become readable records on A4.
                    for row in rows:
                        for label, value in zip(header, row, strict=False):
                            story.append(Paragraph("<b>" + escape(label) + "</b> · " + markup(value), body))
                        story.append(Spacer(1, 3*mm))
                continue
            if line:
                line = re.sub(r"^#{1,6}\s+", "", line)
                story.append(Paragraph(markup(line), body))
            i += 1
        story.append(Spacer(1, 3*mm))
    story.append(Paragraph("Sources and references", styles["Heading2"]))
    for s in report.sources:
        label = f"[{s['number']}] {s.get('title', 'Source')} | {s.get('url') or 'Private record'} | Retrieved {s.get('retrieved_at') or 'unknown'}"
        url = external_url(s.get("url"))
        story.append(Paragraph(escape(label) + (f" · <link href={quoteattr(url)}>Open source</link>" if url else ""), body))
    if not report.sources:
        story.append(Paragraph("No supporting sources recorded.", body))
    story.append(Paragraph("Edited claims require human evidence review.", body))
    def footer(canvas, _doc):
        canvas.setFillColor(colors.HexColor("#254B35"))
        canvas.setFont("Helvetica", 9)
        canvas.drawString(20*mm, 12*mm, "AGROVERSE AI")
        canvas.drawRightString(A4[0]-20*mm, 12*mm, f"Page {_doc.page}")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
