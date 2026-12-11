from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "pdf" / "wheat-100mt-export-research-2026-12-09.pdf"


class NumberedDocTemplate(BaseDocTemplate):
    def __init__(self, filename, **kwargs):
        super().__init__(filename, **kwargs)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="normal")
        self.addPageTemplates([PageTemplate(id="report", frames=frame, onPage=draw_header_footer)])


def draw_header_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#D9E2E8"))
    canvas.line(doc.leftMargin, 16 * mm, A4[0] - doc.rightMargin, 16 * mm)
    canvas.setFillColor(colors.HexColor("#52616B"))
    canvas.setFont("Helvetica", 8)
    canvas.drawString(doc.leftMargin, 10 * mm, "AGROVERSE AI | Trade research brief")
    canvas.drawRightString(A4[0] - doc.rightMargin, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


styles = getSampleStyleSheet()
styles.add(ParagraphStyle(
    name="CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=25,
    leading=30, textColor=colors.HexColor("#173B35"), spaceAfter=8,
))
styles.add(ParagraphStyle(
    name="CoverSub", parent=styles["Normal"], fontName="Helvetica", fontSize=11,
    leading=16, textColor=colors.HexColor("#52616B"), spaceAfter=5,
))
styles.add(ParagraphStyle(
    name="H1x", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=16,
    leading=20, textColor=colors.HexColor("#173B35"), spaceBefore=10, spaceAfter=7,
))
styles.add(ParagraphStyle(
    name="H2x", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11,
    leading=14, textColor=colors.HexColor("#9A5B18"), spaceBefore=8, spaceAfter=5,
))
styles.add(ParagraphStyle(
    name="Bodyx", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.2,
    leading=13.5, textColor=colors.HexColor("#243238"), spaceAfter=6,
))
styles.add(ParagraphStyle(
    name="Smallx", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.4,
    leading=10, textColor=colors.HexColor("#52616B"), spaceAfter=3,
))
styles.add(ParagraphStyle(
    name="Cell", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.1,
    leading=9.1, textColor=colors.HexColor("#243238"), spaceAfter=0,
))
styles.add(ParagraphStyle(
    name="CellHead", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=7.2,
    leading=9.2, textColor=colors.white, spaceAfter=0,
))
styles.add(ParagraphStyle(
    name="Quote", parent=styles["BodyText"], fontName="Helvetica", fontSize=9,
    leading=13, leftIndent=12, rightIndent=12, borderColor=colors.HexColor("#DCA85A"),
    borderWidth=1, borderPadding=8, backColor=colors.HexColor("#FFF8EC"), spaceAfter=8,
))


def p(text, style="Bodyx"):
    return Paragraph(text, styles[style])


def bullet(text):
    return p(f"&#8226; {text}", "Bodyx")


def build_story():
    story = []
    story.append(Spacer(1, 32 * mm))
    story.append(p("100 MT Wheat Export Research Brief", "CoverTitle"))
    story.append(p("India-origin bulk wheat | Worldwide buyer discovery", "CoverSub"))
    story.append(Spacer(1, 6 * mm))
    story.append(p("Prepared 9 December 2026", "CoverSub"))
    story.append(p("Public research only. No outreach sent. Public contact does not prove live buyer intent.", "CoverSub"))
    story.append(Spacer(1, 22 * mm))
    story.append(Table([
        [p("Decision snapshot", "CellHead"), p("What it means", "CellHead")],
        [p("Best first lead", "Cell"), p("Gold Grain Trading FZ-LLC, UAE: its own site says it is actively sourcing cargo and invites firm offers.", "Cell")],
        [p("Key compliance gate", "Cell"), p("Verify exact HS code, IEC, destination import rules, quality documents, and shipment-date policy before quoting firm terms.", "Cell")],
        [p("Commercial fit", "Cell"), p("100 MT is more likely to fit a regional importer, miller, foodservice distributor, or trader accepting a trial lot than a state tender.", "Cell")],
    ], colWidths=[42 * mm, 118 * mm], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173B35")),
        ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#E9F1ED")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD8D1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ])))
    story.append(PageBreak())

    story.append(p("1. Product and compliance assumptions", "H1x"))
    story.append(p("This brief assumes food-grade common wheat or durum wheat, not seed wheat; 100 metric tonnes; India origin; HS family 1001; and a quote-ready commercial discussion. No price is invented because grade, protein, moisture, test weight, packaging, loading port, destination port, freight, insurance, and Incoterm are unknown.", "Bodyx"))
    story.append(p("Before a firm offer, provide variety, protein, moisture, test weight, foreign matter, crop year, packing, inspection method, certificate-of-analysis format, phytosanitary requirements, loading port, shipment window, Incoterm, payment terms, and partial-shipment terms.", "Bodyx"))

    story.append(p("2. India export-policy checkpoint", "H1x"))
    story.append(p("DGFT Notification 35/2026-27 dated 24 August 2026 changed wheat under ITC(HS) 10011900 and 10019910 from prohibited to free with immediate effect. Notification 34/2026-27 changed wheat or meslin flour and related products under HS 11010000 from prohibited to free. Confirm current customs implementation, exact code, exporter IEC, APEDA/RCMC requirements, destination import permissions, phytosanitary documents, and product-specific quality controls before accepting an order.", "Bodyx"))
    story.append(p("APEDA lists Nepal, UAE, Bhutan, and Iraq among major wheat destinations for 2025-26. Its cereals profile lists Saudi Arabia, Iran, UAE, Benin, Iraq, Bangladesh, Togo, Guinea, Nepal, Yemen, USA, and Cote d'Ivoire among major cereal destinations. These are market signals, not buyer confirmations.", "Bodyx"))

    story.append(p("3. Public buyer and trade-partner shortlist", "H1x"))
    rows = [[p(x, "CellHead") for x in ["Priority", "Company / market", "Fit and evidence", "Public contact", "Status"]]]
    data = [
        ("1", "Gold Grain Trading FZ-LLC\nUAE", "Wheat trading; public site says actively sourcing cargo and invites firm offers.", "m.sultan@goldgrainae.com\ninfo@goldgrainae.com\n+971 50 207 4340", "Strongest lead; verify 100 MT fit"),
        ("2", "Horus Trade\nEgypt", "Imports wheat and sells to mills, feed factories, and farms.", "info@horustrade.net\n+20 6 111 51 40/42", "High fit; no public RFQ"),
        ("3", "Afri-Vision\nEgypt", "Grain importer working with wheat suppliers from 10+ countries.", "Contact@afrivision-egypt.com\nm.said@afrivision-egypt.com\n+20 111 1403 060", "High fit; verify current demand"),
        ("4", "National Grains Company\nSaudi Arabia", "Official contact page has sales route and Riyadh/Yanbu locations.", "9200 32121\nngco.com.sa/en/contact", "Medium-high fit; no email listed"),
        ("5", "Hiang Li Trading\nSingapore", "Imports and exports commodities including wheat flour; India sourcing network.", "info@hiangli.com.sg\n+65 6755 2444", "Medium; flour focus"),
        ("6", "Wheat & Beyond\nSingapore", "Wholesale and food-service flour channel.", "sales@wheatbeyond.com.sg\n+65 6289 5154", "Medium; likely flour"),
        ("7", "GrainArk\nKenya", "Staple-food value chain, storage, logistics, and marketing.", "tkaru@grainark.com\n+254 717 920 994", "Medium; role to confirm"),
        ("8", "Tabora Millers\nKenya", "Invites bulk supply, grain procurement, and distribution partnerships.", "info@taboramillers.co.ke\n+254 729 207 727", "Medium-high; verify grade"),
        ("9", "Riegarsir Nigeria\nNigeria", "Publicly positions itself as a grain-procurement business.", "contact@riegarsir.com\n+234 803 965 2400", "Medium; verify import route"),
        ("10", "Cargill Kenya\nKenya", "Official page says Kenya activities include wheat trading.", "Official route at\ncargill.com/worldwide/kenya", "Strategic channel; not confirmed buyer"),
    ]
    for row in data:
        rows.append([p(row[0], "Cell"), p(row[1].replace("\n", "<br/>"), "Cell"), p(row[2], "Cell"), p(row[3].replace("\n", "<br/>"), "Cell"), p(row[4], "Cell")])
    table = Table(rows, colWidths=[13 * mm, 29 * mm, 57 * mm, 40 * mm, 28 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173B35")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7F5")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D4CF")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)
    story.append(PageBreak())

    story.append(p("4. Trade evidence and market context", "H1x"))
    story.append(bullet("UN Comtrade describes its trade-statistics product as official country-reported imports and exports by partner and commodity. HS 1001 is wheat and meslin. Use it for country-level trade flows, not as proof that a named company is buying."))
    story.append(bullet("World Bank WITS, using UN Comtrade data, reports India's 2024 HS 1001 exports to the world at 72,048,500 kg and USD 22,318.95 thousand. Treat this as a statistical reference, not a quotation or current availability signal."))
    story.append(bullet("FAOSTAT's current trade coverage runs through 2024, while UN Comtrade and WITS expose more recent country-reporting views where available. Store source, period, reporter, partner, HS code, unit, and retrieval date in any import."))
    story.append(bullet("A 100 MT shipment is a small commercial lot compared with bulk-vessel trade. Regional importers, millers, foodservice distributors, and traders are more practical first targets than a major state tender."))

    story.append(p("5. Approval-required outreach draft", "H1x"))
    story.append(p("Subject: India-origin wheat - 100 MT offer - specification and destination request", "H2x"))
    story.append(p("Hello [name/team],<br/><br/>We can discuss an India-origin wheat lot of 100 metric tonnes for [destination]. Please confirm whether you are currently buying wheat or wheat flour and share your required grade, protein, moisture, packaging, delivery port, shipment window, Incoterm, inspection standard, and payment instrument.<br/><br/>We can then return a specification sheet, certificate-of-analysis format, origin and compliance documents, and a firm commercial offer subject to availability and export clearance.<br/><br/>Regards,<br/>[approved sender name]<br/>[company]<br/>[official website]", "Quote"))
    story.append(p("Draft only. No message has been sent. AGROVERSE outreach requires explicit per-draft human approval before export or individual sending.", "Smallx"))

    story.append(p("6. Verification checklist before contract", "H1x"))
    for item in [
        "Confirm supplier identity, IEC, GST, APEDA/RCMC status where applicable, bank account name, and beneficial ownership.",
        "Confirm exact HS code and current DGFT/Customs treatment on the shipment date.",
        "Confirm destination import licence, quota or tariff, SPS rules, phytosanitary certificate, fumigation, labelling, and residue limits.",
        "Confirm quality with independent inspection or a buyer-approved lab.",
        "Confirm Incoterm, loading port, freight, insurance, demurrage, shipment window, and document set.",
        "Confirm payment risk controls. An email reply is not a purchase order or proof of funds.",
        "Keep government trade statistics, marketplace listings, supplier verification, and buyer intent as separate evidence types.",
    ]:
        story.append(bullet(item))

    story.append(p("7. Confidence and limitations", "H1x"))
    story.append(p("Confidence is high for the quoted public statements and contact details as displayed on the cited pages at retrieval time. Confidence is medium for commercial fit and low for live buying intent because no public source reviewed here proves that any listed company currently wants exactly 100 MT at the required grade for the user's destination. Re-check every contact, policy, and import rule immediately before outreach or contracting.", "Bodyx"))

    story.append(PageBreak())
    story.append(p("Sources", "H1x"))
    sources = [
        "Gold Grain Trading FZ-LLC - https://www.goldgrainae.com/",
        "Horus Trade - https://horusgroup.co/contact-us/",
        "Afri-Vision - https://afrivision-egypt.com/index.php",
        "National Grains Company - https://ngco.com.sa/en/contact",
        "Hiang Li Trading - https://hiangli.com.sg/",
        "Wheat Singapore - https://wheatsg.com/pages/contact-us",
        "GrainArk - https://grainark.com/contact/",
        "Tabora Millers - https://taboramillers.co.ke/contact/",
        "Riegarsir Nigeria - https://riegarsir.com/contact-us/",
        "Cargill Kenya - https://www.cargill.com/worldwide/kenya",
        "UN Comtrade - https://comtradeplus.un.org/en/trade-statistics?cmd=1001",
        "World Bank WITS - https://wits.worldbank.org/trade/comtrade/en/country/IND/year/2024/tradeflow/Exports/partner/ALL/product/1001",
        "FAOSTAT - https://www.fao.org/statistics/highlights-archive/highlights-detail/agricultural-production-statistics-2010-2024/",
        "APEDA wheat - https://apeda.gov.in/Wheat",
        "APEDA cereals - https://apeda.gov.in/Cereals",
        "DGFT Notification 35/2026-27 - https://www.caalley.com/dgft26/noti35.pdf",
        "DGFT Notification 34/2026-27 - https://egazette.gov.in/WriteReadData/2026/275777.pdf",
    ]
    for idx, source in enumerate(sources, 1):
        story.append(p(f"{idx}. {source}", "Smallx"))
    story.append(Spacer(1, 6 * mm))
    story.append(p("Retrieved 9 December 2026. This report is informational and is not legal, customs, tax, sanctions, or financial advice.", "Smallx"))
    return story


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = NumberedDocTemplate(
        str(OUT), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=16 * mm, bottomMargin=21 * mm, title="100 MT Wheat Export Research Brief",
        author="AGROVERSE AI",
    )
    doc.build(build_story())
    print(OUT)


if __name__ == "__main__":
    main()
