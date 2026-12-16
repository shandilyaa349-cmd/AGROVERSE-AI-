"""Build a 15-slide internal investor deck from local synthetic assets."""

from pathlib import Path

from build_investor_financials import simulate
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs" / "investor"
OUT = FOLDER / "AGROVERSE_INVESTOR_PITCH.pptx"
FOREST = "254B35"
DEEP = "183B29"
IVORY = "F7F6F1"
PAPER = "FFFEFA"
TEXT = "20291F"
MUTED = "586254"
LINE = "DEDECF"
LEAF = "DCE9D8"
GOLD = "C18328"
WHITE = "FFFFFF"


def rgb(color):
    return RGBColor.from_string(color)


def box(slide, x, y, w, h, color, radius=False, border=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                   Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color)
    if border:
        shape.line.color.rgb = rgb(border)
    else:
        shape.line.fill.background()
    if radius:
        shape.adjustments[0] = .10
    return shape


def label(slide, x, y, w, h, value, size=18, color=TEXT, bold=False, align=None, link=None):
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0)
    tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    if align is not None:
        p.alignment = align
    run = p.add_run()
    run.text = value
    run.font.name = "Aptos"
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    if link:
        run.hyperlink.address = link
    return shape


def standard(prs, section, title, sub=""):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(IVORY)
    box(slide, .55, .43, .12, .28, GOLD)
    label(slide, .82, .40, 10, .33, section.upper(), 11, FOREST, True)
    label(slide, .8, .88, 11.9, .66, title, 32, TEXT, True)
    if sub:
        label(slide, .82, 1.60, 11.8, .45, sub, 15, MUTED)
    box(slide, .8, 7.03, 11.75, .012, LINE)
    label(slide, .8, 7.11, 5, .22, "AGROVERSE AI   /   INTERNAL DRAFT", 9, MUTED, True)
    label(slide, 11.6, 7.11, .9, .22, f"{len(prs.slides):02d} / 15", 9, MUTED, align=PP_ALIGN.RIGHT)
    return slide


def card(slide, x, y, w, h, eyebrow, title, body):
    box(slide, x, y, w, h, PAPER, True, LINE)
    label(slide, x + .22, y + .20, w - .44, .30, eyebrow.upper(), 11, FOREST, True)
    label(slide, x + .22, y + .65, w - .44, .62, title, 22, TEXT, True)
    label(slide, x + .22, y + 1.40, w - .44, h - 1.63, body, 16, MUTED)


def image_fit(slide, filename, x, y, w, h):
    path = FOLDER / "assets" / filename
    with Image.open(path) as img:
        iw, ih = img.size
    scale = min(w / iw, h / ih)
    ww, hh = iw * scale, ih * scale
    slide.shapes.add_picture(str(path), Inches(x + (w - ww) / 2), Inches(y + (h - hh) / 2),
                             Inches(ww), Inches(hh))


def source(slide, text, url):
    label(slide, .84, 6.66, 11.7, .27, text, 10, MUTED, link=url)


def main():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(DEEP)
    for i in range(7):
        box(s, 8.5 + i * .62, 1.2 + i * .43, .11, 4.9 - i * .43, "42674C", True)
    box(s, .9, .8, .43, .43, GOLD, True)
    label(s, 1.5, .79, 6, .45, "AGROVERSE AI", 19, WHITE, True)
    label(s, .9, 2.0, 8.0, 2.15, "A sourcing workspace for agricultural trade", 40, WHITE, True)
    label(s, .92, 4.5, 7.0, .75, "India-first supplier discovery and source-backed market research", 21, LEAF)
    label(s, .92, 6.65, 9, .3, "INVESTOR PRESENTATION   /   INTERNAL DRAFT   /   DEC 2026", 11, LEAF, True)

    s = standard(prs, "Problem", "Cross-border sourcing is fragmented",
                 "Customer pain hypotheses to test in the pilot")
    for x, e, t, b in [
        (.8, "01 / Buyers", "Evidence scattered", "Specifications, origin and supplier evidence arrive in different formats."),
        (4.83, "02 / Suppliers", "Demand uncertain", "Exporters need relevant requests and enough detail to prepare a quote."),
        (8.86, "03 / Analysts", "Research repeated", "Trade statistics and source dates need checking before decisions.")]:
        card(s, x, 2.55, 3.68, 3.55, e, t, b)

    s = standard(prs, "Solution", "One workspace for research and coordination",
                 "A structured path from market context to a documented sourcing decision")
    for i, (title, body) in enumerate([
        ("Research", "Review dated sources and trade context"),
        ("Discover", "Search listings and company profiles"),
        ("Coordinate", "Shortlist, request quotes and compare")]):
        card(s, .8 + i * 4.03, 2.55, 3.68, 3.55, f"0{i+1} / Workflow", title, body)

    s = standard(prs, "Product", "A real interface with synthetic examples",
                 "Local mobile screenshots · illustrative states, no customer data")
    label(s, .9, 2.55, 4.7, 1.0, "Search, research and marketplace views", 25, TEXT, True)
    label(s, .9, 3.8, 4.7, 1.55, "The interface exposes source limitations and trade details. ASK is shown in deterministic offline mode.", 17, MUTED)
    for i, (name, caption) in enumerate([("home-390.png", "Home"), ("ask-390.png", "ASK AI"), ("marketplace-390.png", "Marketplace")]):
        x = 5.9 + i * 2.25
        image_fit(s, name, x, 2.12, 2.05, 4.35)
        label(s, x, 6.48, 2.05, .28, caption, 11, MUTED, True, PP_ALIGN.CENTER)

    s = standard(prs, "Research workflow", "From a question to a reviewable shortlist",
                 "Illustrative India–UAE basmati workflow")
    steps = [("Ask", "Define product and lane"), ("Review", "Inspect source dates"), ("Discover", "Filter suppliers"),
             ("Compare", "Check MOQ and evidence"), ("Request", "Confirm an RFQ")]
    for i, (title, body) in enumerate(steps):
        x = .8 + i * 2.42
        box(s, x, 2.7, 2.18, 3.0, PAPER, True, LINE)
        label(s, x + .18, 2.95, 1.8, .4, f"0{i+1}", 16, FOREST, True)
        label(s, x + .18, 3.52, 1.8, .5, title, 22, TEXT, True)
        label(s, x + .18, 4.15, 1.8, 1.15, body, 15, MUTED)
    source(s, "Source scope matters · Government statistics do not verify individual buyers", "https://comtradeplus.un.org/en/trade-statistics?cmd=01")

    s = standard(prs, "Experience", "Value on both sides of the marketplace",
                 "Workflow benefits are hypotheses pending customer validation")
    card(s, .8, 2.45, 5.6, 3.8, "Buyer", "Compare with context",
         "Review specifications, indicative terms and verification scope. Save suppliers and prepare an RFQ.")
    card(s, 6.85, 2.45, 5.6, 3.8, "Supplier", "Respond to relevant demand",
         "Present a commodity listing, review matching RFQs and submit a quotation for buyer review.")

    s = standard(prs, "Market", "An exporter-only software opportunity proxy",
                 "Annualized hypothetical revenue · INR 4,999/month per supplier")
    for i, (tag, value, detail) in enumerate([
        ("TAM proxy", "₹190.17 cr", "31,702 historical RCMCs × ₹59,988/year"),
        ("SAM hypothesis", "₹19.02 cr", "10% reachable subset · 3,170 organizations"),
        ("SOM hypothesis", "₹0.95 cr", "5% of SAM · 159 paying suppliers")]):
        x = .8 + i * 4.03
        box(s, x, 2.55, 3.68, 3.4, PAPER, True, LINE)
        label(s, x+.22, 2.82, 3.24, .35, tag.upper(), 11, FOREST, True)
        label(s, x+.22, 3.35, 3.24, .75, value, 25, TEXT, True)
        label(s, x+.22, 4.25, 3.24, 1.2, detail, 15, MUTED)
    source(s, "APEDA FY2024–25 report §4.1 · Historical certificate count, not verified active firms",
           "https://apeda.gov.in/sites/default/files/annual_report/APEDA_Annual_Report_English_2024_25.pdf#page=18")

    s = standard(prs, "Customers", "Start with a focused trade lane",
                 "Proposed pilot · Indian basmati rice to UAE buyers")
    for i, (e, t, b) in enumerate([
        ("Supply", "Indian exporters", "Mills and exporters with documented rice specifications and export readiness."),
        ("Demand", "UAE importers", "Importers and distributors with a specific sourcing need and decision owner."),
        ("Adjacent", "Research teams", "Trade analysts who need reusable evidence and dated market reports.")]):
        card(s, .8 + i*4.03, 2.5, 3.68, 3.75, e, t, b)
    source(s, "Trade context · FY2024–25 India–UAE basmati exports USD 364.48m",
           "https://www.commerce.gov.in/wp-content/uploads/2025/09/SQ-373-EP.pdf")

    s = standard(prs, "Business model", "Free discovery, proposed organization plans",
                 "Hypothetical prices per month · billing remains disabled")
    for i, (t, p, b) in enumerate([
        ("Free", "₹0", "Basic discovery and RFQ participation"),
        ("Pro Buyer", "₹6,999", "Expanded research and sourcing workflow"),
        ("Pro Supplier", "₹4,999", "Expanded buyer research and RFQ workflow"),
        ("Enterprise", "₹35,000", "Proposed team capacity and support")]):
        x = .8 + i*3.02
        box(s, x, 2.6, 2.76, 3.45, PAPER, True, LINE)
        label(s, x+.2, 2.9, 2.36, .4, t, 16, FOREST, True)
        label(s, x+.2, 3.52, 2.36, .65, p, 25, TEXT, True)
        label(s, x+.2, 4.42, 2.36, 1.25, b, 14, MUTED)

    s = standard(prs, "Competition", "Established alternatives already serve trade teams",
                 "Public vendor descriptions · feature depth and outcomes require validation")
    rows = [
        ("Alibaba", "Broad B2B sourcing and RFQs", "Regional membership pricing varies"),
        ("Tridge", "Agri-food intelligence and trade hub", "Current public price unconfirmed"),
        ("ImportGenius", "Shipment data and AI profiling on some plans", "US plans from USD 229/month"),
        ("AGROVERSE", "India-first agricultural workflow", "Proposed pricing · unvalidated"),
    ]
    for i, (name, capability, price) in enumerate(rows):
        y = 2.35 + i * .93
        box(s, .8, y, 11.72, .78, LEAF if i == 3 else PAPER, True, LINE)
        label(s, 1.05, y+.1, 2.1, .56, name, 17, FOREST, True)
        label(s, 3.25, y+.1, 5.0, .56, capability, 15, TEXT)
        label(s, 8.5, y+.1, 3.7, .56, price, 14, MUTED)
    source(s, "Public pricing reviewed Dec 2026 · ImportGenius monthly plan", "https://www.importgenius.com/pricing")

    s = standard(prs, "Differentiation", "The advantage to validate",
                 "A focused hypothesis, with measurable outcomes")
    for i, (t, b) in enumerate([
        ("India-first context", "Measure whether commodity-specific guidance saves research time."),
        ("Evidence scope", "Test whether dated sources and explicit verification scope improve decisions."),
        ("Connected workflow", "Measure useful responses and repeat sourcing across shortlist and RFQ steps.")]):
        card(s, .8+i*4.03, 2.5, 3.68, 3.75, f"Test {i+1}", t, b)

    s = standard(prs, "Validation", "Commercial traction remains TBD",
                 "Local tests establish software behavior. Customer outcomes need evidence.")
    for i, (t, b) in enumerate([
        ("Customers", "TBD · authorized pilot organizations"),
        ("Revenue", "TBD · no verified paid subscriptions"),
        ("Retention", "TBD · measure repeat sourcing"),
        ("Partners", "TBD · no confirmed partnerships")]):
        x = .8 + (i % 2)*6.0
        y = 2.35 + (i // 2)*1.7
        box(s, x, y, 5.65, 1.4, PAPER, True, LINE)
        label(s, x+.22, y+.15, 5.2, .4, t, 18, FOREST, True)
        label(s, x+.22, y+.65, 5.2, .55, b, 15, MUTED)

    s = standard(prs, "Roadmap", "Validate before expanding",
                 "Milestones depend on release approval and measured customer value")
    for i, (e, t, b) in enumerate([
        ("Year 1", "Pilot the lane", "Secure staging, recruit an opt-in cohort and test sourcing and pricing."),
        ("Year 2", "Extend selectively", "Evaluate turmeric or Saudi basmati using retention and cost evidence."),
        ("Year 3", "Scale proven use", "Assess enterprise needs and expand only where economics support it.")]):
        card(s, .8+i*4.03, 2.5, 3.68, 3.75, e, t, b)

    s = standard(prs, "Financials", "Illustrative base-case revenue",
                 "INR lakh · hypothetical subscription model · no actual revenue asserted")
    data = simulate(1)
    yearly = [sum(m["revenue"] for m in data[y*12:(y+1)*12]) / 100000 for y in range(3)]
    for i, value in enumerate(yearly):
        x = 1.2 + i*3.95
        height = 3.25 * value / max(yearly)
        box(s, x+.4, 5.9-height, 2.25, height, FOREST if i == 2 else "6C9271", True)
        label(s, x+.25, 5.9-height-.45, 2.55, .38, f"{value:.2f}", 17, TEXT, True, PP_ALIGN.CENTER)
        label(s, x+.25, 6.02, 2.55, .36, f"Year {i+1}", 15, MUTED, True, PP_ALIGN.CENTER)
    label(s, .85, 6.65, 11.6, .28, "Assumes unapproved prices, conversion and churn · see editable 36-month model", 10, MUTED)

    s = standard(prs, "Fundraising", "Funding objectives and ask",
                 "Funding amount and valuation · TBD for founder review")
    for i, (pct, t) in enumerate([("40%", "Product & engineering"), ("25%", "Data & research"),
                                   ("20%", "Customer validation"), ("15%", "Security & operations")]):
        y = 2.35 + i*.89
        box(s, .8, y, 11.7, .7, PAPER, True, LINE)
        label(s, 1.05, y+.08, 1.3, .53, pct, 19, FOREST, True)
        label(s, 2.6, y+.08, 9.5, .53, t, 18, TEXT, True)
    label(s, .85, 6.15, 11.6, .5, "Illustrative allocation · prioritize secure staging, pilot evidence and repeatable unit economics", 14, MUTED)
    assert len(prs.slides) == 15
    prs.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
