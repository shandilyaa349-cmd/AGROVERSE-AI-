"""PDF report rendering for evidence-backed ASK research results."""

from __future__ import annotations

from io import BytesIO
from textwrap import wrap
from typing import Any
from urllib.parse import urlsplit


def build_ask_report_pdf(
    *,
    goal: str,
    result_summary: dict[str, Any],
    companies: list[Any],
    contacts: list[Any],
    checks: list[Any],
    evidences: list[Any] | None = None,
) -> bytes:
    """Create a compact, printable report without adding unverifiable data."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    width, height = A4
    left = 18 * mm
    y = height - 18 * mm

    def new_page() -> None:
        nonlocal y
        pdf.showPage()
        y = height - 18 * mm

    def line(
        text: str, *, bold: bool = False, size: float = 9, gap: float = 4.5,
        url: str | None = None,
    ) -> None:
        nonlocal y
        font = "Helvetica-Bold" if bold else "Helvetica"
        available = width - 2 * left
        for chunk in wrap(str(text), width=112, break_on_hyphens=False):
            while chunk:
                part = chunk
                if pdf.stringWidth(part, font, size) > available:
                    while pdf.stringWidth(part, font, size) > available:
                        part = part[:-1]
                    if not url and (space := part.rfind(" ")) > 0:
                        part = part[:space]
                if y < 20 * mm:
                    new_page()
                pdf.setFont(font, size)
                pdf.setFillColor(colors.HexColor("#1d5941" if url else "#20291f"))
                pdf.drawString(left, y, part)
                if url:
                    text_width = pdf.stringWidth(part, font, size)
                    pdf.linkURL(url, (left, y - 2, left + text_width, y + size), relative=0)
                y -= max(size + 2, gap * mm / 2)
                chunk = chunk[len(part):].lstrip()

    def source(label: str, raw_url: Any, when: Any = None) -> None:
        stamp = when.isoformat() if hasattr(when, "isoformat") else when
        line(f"{label}" + (f" | Observed: {stamp}" if stamp else ""), bold=True, size=8.5)
        url = raw_url.strip() if isinstance(raw_url, str) else ""
        try:
            parsed = urlsplit(url)
            safe = (
                parsed.scheme in {"https", "http"} and parsed.hostname
                and parsed.username is None and parsed.password is None
                and not any(char.isspace() or ord(char) < 32 for char in url)
            )
        except ValueError:
            safe = False
        if safe:
            line(url, size=8, url=url)
        else:
            line("No public web source recorded.", size=8)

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
        if company.company_type in {"supplier", "both"}:
            capacity = company.capacity_summary
            line(
                f"Reported capacity: {capacity}" if capacity else "Capacity: not confirmed",
                size=8.5, gap=4,
            )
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

    line("Source evidence", bold=True, size=11, gap=5)
    names_by_id = {company.id: company.legal_name for company in companies}

    def company_label(item: Any) -> str:
        name = names_by_id.get(item.discovered_company_id)
        return f" | {name}" if name else ""

    for evidence in evidences or []:
        source(
            f"Evidence - {evidence.field_name}{company_label(evidence)}",
            evidence.source_url, evidence.retrieved_at,
        )
        if evidence.field_value:
            line(f"Recorded value: {evidence.field_value}", size=8)
        if evidence.record_period:
            line(f"Record period: {evidence.record_period}", size=8)
        line(f"Evidence status: {evidence.verification_status}", size=8)
        if evidence.is_conflicting:
            line("Conflicting observation; check against other sources.", size=8)
        if evidence.limitations:
            line(f"Limitations: {evidence.limitations}", size=8)
    for check in checks:
        source(
            f"Registry source - {check.registry_type}{company_label(check)}",
            check.source_url, check.checked_at,
        )
        if check.limitations:
            line(f"Limitations: {check.limitations}", size=8)
    for contact in contacts:
        source(
            f"Contact source - {contact.contact_type}{company_label(contact)}",
            contact.source_url, contact.retrieved_at,
        )
    citations = result_summary.get("citations")
    for citation in citations if isinstance(citations, list) else []:
        if isinstance(citation, dict):
            source(
                f"Citation - {citation.get('title') or 'Research source'}",
                citation.get("url"), citation.get("retrieved_at"),
            )
    if not (evidences or checks or contacts or citations):
        line("No structured sources were recorded for this run.", size=8)
    y -= 3 * mm

    limitations = result_summary.get("limitations") or []
    if limitations:
        line("Limitations", bold=True, size=11, gap=5)
        for limitation in limitations:
            line(f"- {limitation}", size=8.5, gap=4)

    line("Governance: contacts are public observations, not proof of ownership, buyer intent, deliverability, or an active RFQ. Outreach drafts require explicit human approval before export or send.", size=8, gap=4)
    pdf.save()
    return output.getvalue()
