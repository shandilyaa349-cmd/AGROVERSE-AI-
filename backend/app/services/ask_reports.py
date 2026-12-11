"""PDF report rendering for evidence-backed ASK research results."""

from __future__ import annotations

from io import BytesIO
from textwrap import wrap
from typing import Any


def build_ask_report_pdf(
    *,
    goal: str,
    result_summary: dict[str, Any],
    companies: list[Any],
    contacts: list[Any],
    checks: list[Any],
) -> bytes:
    """Create a compact, printable report without adding unverifiable data."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    _, height = A4
    styles = getSampleStyleSheet()
    _ = styles  # Keep reportlab style initialization explicit for future branding.
    left = 18 * mm
    y = height - 18 * mm

    def new_page() -> None:
        nonlocal y
        pdf.showPage()
        y = height - 18 * mm

    def line(text: str, *, bold: bool = False, size: float = 9, gap: float = 4.5) -> None:
        nonlocal y
        if y < 20 * mm:
            new_page()
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        pdf.setFillColor(colors.HexColor("#20291f"))
        for part in wrap(str(text), width=112):
            if y < 20 * mm:
                new_page()
            pdf.drawString(left, y, part[:150])
            y -= gap * mm / 2

    pdf.setTitle("AGROVERSE AI ASK Research Report")
    line("AGROVERSE AI", bold=True, size=16, gap=7)
    line("Evidence-backed agricultural trade research report", size=10, gap=6)
    line(f"Goal: {goal}", size=9, gap=5)
    line(f"Generated: {result_summary.get('generated_at') or 'current ASK run'}", size=8, gap=4)
    y -= 3 * mm

    line("Research summary", bold=True, size=11, gap=5)
    summary_text = str(result_summary.get("answer_markdown") or "No narrative summary was returned.")
    for paragraph in summary_text.splitlines():
        if paragraph.strip():
            line(paragraph.replace("**", "").replace("`", ""), size=8.5, gap=4)
    y -= 3 * mm

    line(f"Evidence-backed company records: {len(companies)}", bold=True, size=11, gap=5)
    contact_by_company: dict[Any, list[Any]] = {}
    for contact in contacts:
        contact_by_company.setdefault(contact.discovered_company_id, []).append(contact)
    checks_by_company: dict[Any, list[Any]] = {}
    for check in checks:
        checks_by_company.setdefault(check.discovered_company_id, []).append(check)

    for index, company in enumerate(companies, start=1):
        line(f"{index}. {company.legal_name}", bold=True, size=10, gap=5)
        line(
            f"Country: {company.country_code or 'not confirmed'} | Type: {company.company_type} | "
            f"Activity: {company.buyer_activity_status} | Verification: {company.verification_state}",
            size=8.5,
            gap=4,
        )
        line(f"Website: {company.website or 'not found'}", size=8.5, gap=4)
        company_contacts = contact_by_company.get(company.id, [])
        line(
            "Published contacts: "
            + (", ".join(f"{c.contact_type}: {c.normalized_value}" for c in company_contacts) or "not found"),
            size=8.5,
            gap=4,
        )
        company_checks = checks_by_company.get(company.id, [])
        line(
            "Registry checks: "
            + (", ".join(f"{c.registry_type}: {c.status}" for c in company_checks) or "not checked"),
            size=8.5,
            gap=4,
        )
        y -= 2 * mm

    limitations = result_summary.get("limitations") or []
    if limitations:
        line("Limitations", bold=True, size=11, gap=5)
        for limitation in limitations:
            line(f"- {limitation}", size=8.5, gap=4)

    line("Governance: contacts are public observations, not proof of ownership, buyer intent, deliverability, or an active RFQ. Outreach drafts require explicit human approval before export or send.", size=8, gap=4)
    pdf.save()
    return output.getvalue()
