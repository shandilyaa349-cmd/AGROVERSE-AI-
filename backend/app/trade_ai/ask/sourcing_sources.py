"""Directory references for sourcing. Automated extraction requires a separate licence."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

from app.core.country_reference import COUNTRIES


@dataclass(frozen=True)
class DirectorySource:
    name: str
    domain: str
    directory_url: str
    policy_url: str
    access_note: str


DIRECTORY_SOURCES = (
    DirectorySource("APEDA", "apeda.gov.in", "https://apeda.gov.in/exporter-directory",
                    "https://apeda.gov.in/sites/default/files/documents/2024-07/Copyright_Policy.pdf",
                    "Public exporter directory. Reproduction requires permission."),
    DirectorySource("FIEO", "fieo.org", "https://fieo.org/ViewExporters.php",
                    "https://fieo.org/index_search.php", "Directory visible; automated reuse permission unconfirmed."),
    DirectorySource("IndiaMART", "indiamart.com", "https://www.indiamart.com/",
                    "https://www.indiamart.com/terms-of-use.html", "Systematic retrieval requires written permission."),
    DirectorySource("TradeIndia", "tradeindia.com", "https://www.tradeindia.com/",
                    "https://www.tradeindia.com/about-us/terms/terms_01.html", "Automated downloading requires written consent."),
    DirectorySource("Alibaba", "alibaba.com", "https://www.alibaba.com/",
                    "https://cdn.contract.alibaba.com/terms/b_platform_service_agreement/20260629111612931/20260629111612931.html?lng=en",
                    "Systematic retrieval requires written permission."),
    DirectorySource("Global Sources", "globalsources.com", "https://www.globalsources.com/",
                    "https://s.globalsources.com/SITE/TERMSOFUSE.HTM", "Reuse is restricted; obtain permission for automated sourcing."),
    DirectorySource("Kompass", "kompass.com", "https://www.kompass.com/",
                    "https://gb.kompass.com/l/terms-of-use", "Database use is subject to licence and scope restrictions."),
    DirectorySource("TradeKey", "tradekey.com", "https://www.tradekey.com/",
                    "https://www.tradekey.com/", "Access terms unconfirmed. Obtain permission before automation."),
    DirectorySource("go4WorldBusiness", "go4worldbusiness.com", "https://www.go4worldbusiness.com/",
                    "https://www.go4worldbusiness.com/terms", "Systematic retrieval and compilation are prohibited."),
    DirectorySource("Dubai Chambers", "dubaichambers.com", "https://www.dubaichambers.com/en/resources",
                    "https://www.dubaichambers.com/en/terms-and-conditions/",
                    "Restricted areas and reproduction require authorization."),
)


def directory_source(url: str) -> DirectorySource | None:
    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    return next((source for source in DIRECTORY_SOURCES
                 if host == source.domain or host.endswith("." + source.domain)), None)


def directory_references() -> list[dict[str, str]]:
    return [{"name": source.name, "url": source.directory_url, "policy_url": source.policy_url,
             "access_note": source.access_note} for source in DIRECTORY_SOURCES]


def directory_name_matches(company: str, title: str) -> bool:
    """Match a distinctive full name in a search title, for review only."""
    name = re.findall(r"[a-z0-9]+", company.lower())
    title_words = re.findall(r"[a-z0-9]+", title.lower())
    if not name or len("".join(name)) < 8:
        return False
    return any(title_words[i:i + len(name)] == name for i in range(len(title_words) - len(name) + 1))


def licensed_directory_domains(configured: str) -> list[str]:
    """Accept only exact registry domains explicitly approved by the operator."""
    requested = {part.strip().lower().removeprefix("www.") for part in configured.split(",")}
    return [source.domain for source in DIRECTORY_SOURCES if source.domain in requested]


def directory_candidate_name(title: str, source: DirectorySource) -> str | None:
    """Extract a conservative business-name search hint, never a contact."""
    name = re.split(r"\s+(?:\||·|•|—|–|-)\s+", title, maxsplit=1)[0].strip()
    if (not 8 <= len(name) <= 80 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 &.'-]+", name)
            or not re.search(r"\b(?:llc|ltd|limited|trading|traders|foods|exports|imports|impex|corporation|corp)\b", name, re.I)
            or source.name.casefold() == name.casefold()):
        return None
    return name


COUNTRY_NAMES = {
    "AE": ("United Arab Emirates", "UAE", "Dubai", "Abu Dhabi"),
    "IN": ("India",), "GB": ("United Kingdom", "UK", "Britain"),
    "US": ("United States", "USA"), "SA": ("Saudi Arabia",),
    "PK": ("Pakistan",), "BD": ("Bangladesh",), "LK": ("Sri Lanka",),
    "OM": ("Oman",), "QA": ("Qatar",), "KW": ("Kuwait",),
}

_NEGATIVE_ACTIVITY = re.compile(r"\b(?:not|never|no longer|doesn't|don't|ceased|stopped|formerly|former)\b", re.I)


def _public_page_text(text: str) -> str:
    """Exclude fetch envelope metadata from evidence matching."""
    return "\n".join(line for line in (text or "").splitlines()
                     if not line.strip().startswith(("<untrusted_external_data", "</untrusted_external_data")))


def country_evidence(text: str, requested: str | None) -> str | None:
    """Return a country mentioned in a location or company-role context."""
    if not requested:
        return None
    code = requested.upper()
    aliases = COUNTRY_NAMES.get(code) or ((COUNTRIES[code],) if code in COUNTRIES else ())
    for line in re.split(r"[\n.!?]", _public_page_text(text)):
        if _NEGATIVE_ACTIVITY.search(line):
            continue
        for alias in aliases:
            match = re.search(r"\b" + re.escape(alias) + r"\b", line, re.I)
            if not match or re.search(r"\b(?:to|from|for|into)\s*$", line[:match.start()], re.I):
                continue
            if re.search(r"\b(?:based|located|office|address|headquartered|in|import\w*|export\w*|supplier\w*|buyer\w*)\b", line, re.I):
                return requested.upper()
    return None


def company_location_excerpt(text: str, requested: str | None, name: str = "") -> str | None:
    """Require a location statement or address for a public company lead."""
    if not requested:
        return None
    text = _public_page_text(text)
    code = requested.upper()
    aliases = COUNTRY_NAMES.get(code) or ((COUNTRIES[code],) if code in COUNTRIES else ())
    if not aliases:
        return None
    # A city in an explicit office/address statement can establish location.
    # Keep this list limited to unambiguous trade hubs.
    cities = {
        "AE": ("Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah"),
        "SA": ("Riyadh", "Jeddah", "Dammam"),
        "IN": ("New Delhi", "Mumbai", "Kolkata", "Chennai"),
    }.get(code, ())
    country = r"\b(?:" + "|".join(re.escape(alias) for alias in aliases) + r")\b"
    city = r"\b(?:" + "|".join(re.escape(alias) for alias in cities) + r")\b" if cities else r"(?!)"
    # Company pages often publish a postal address without an “Address” label,
    # or lead a sentence with “Headquartered in ... , our ...”.
    for line in re.split(r"[\n!?]", text):
        if _NEGATIVE_ACTIVITY.search(line):
            continue
        postal = re.search(r"\b(?:p\.?\s*o\.?\s*box|postal code|zip code)\b", line, re.I)
        if postal and (re.search(country, line, re.I) or re.search(city, line, re.I)):
            return line.strip()[:320]
        leading = re.search(r"^\s*(?:headquartered|based|located)\s+in\s+[^,.\n]{0,70}(?:"
                            + country + r"|" + city + r")\s*[,;]\s*(?:we|our)\b", line, re.I)
        if leading:
            return leading.group().strip()[:320]
    location = re.compile(
        r"\b(?:based|located|established|headquartered|registered)\s+in\s+[^\n.!?]{0,70}" + country
        + r"|\b(?:address|head office|registered office|headquarters|office location)\s*[:\-]?\s*"
        + r"[^\n.!?]{0,100}" + country
        + r"|\b(?:based|located|established|headquartered|registered)\s+in\s+(?:the\s+)?" + city
        + r"|\b(?:address|head office|registered office|headquarters|office location)\s*[:\-]?\s*"
        + r"[^\n.!?]{0,100}" + city, re.I,
    )
    for match in location.finditer(text or ""):
        prefix = re.split(r"[\n.!?]", text[max(0, match.start() - 140):match.start()])[-1]
        label = re.match(r"(?:address|head office|registered office|headquarters|office location)\b", match.group(), re.I)
        if not label and re.search(r"\b(?:to|from|for|and|export\w*|ship\w*|serving)\b", match.group(), re.I):
            continue
        subject = rf"(?:\b{re.escape(name)}|\bwe|\bour company|\bour business|\bour office)" if name else (
            r"(?:\bwe|\bour company|\bour business|\bour office)"
        )
        if not label and not re.search(subject + r"\s+(?:(?:is|are|was|were)\s+)?$", prefix, re.I):
            continue
        excerpt = (prefix + match.group()).strip()
        if not _NEGATIVE_ACTIVITY.search(excerpt):
            return excerpt[:320]
    return None


def _activity_clauses(text: str) -> list[str]:
    """Keep separate trading activities from lending evidence to each other."""
    # Preserve a shared object in phrases such as “import and export rice”.
    text = re.sub(r"\b(import\w*|export\w*|suppl\w*|buy\w*|purchas\w*|sourc\w*)\s+"
                  r"(?:and|or|&)\s+(import\w*|export\w*|suppl\w*|buy\w*|purchas\w*|sourc\w*)\b",
                  r"\1 / \2", text, flags=re.I)
    return re.split(r"[\n.!?;]|\s+(?:and|but)\s+(?=(?:we\s+)?(?:import\w*|export\w*|"
                    r"suppl\w*|buy\w*|purchas\w*|procur\w*|sourc\w*|manufactur\w*)\b)", _public_page_text(text), flags=re.I)


def product_evidence(text: str, commodity: str | None, role: str) -> str | None:
    """Require product and trading-role evidence in nearby public text."""
    if not commodity:
        return None
    terms = [word for word in re.findall(r"[a-z0-9]+", commodity.lower()) if len(word) > 2]
    if not terms:
        return None
    buyer = r"import\w*|buy(?:s|ing)?|buyers?|bought|purchas\w*|procur\w*|sourc\w*"
    supplier = r"export\w*|suppl\w*|manufactur\w*|producer\w*"
    role_pattern = r"\b(?:" + (buyer if role == "buyer" else supplier if role == "supplier" else buyer + "|" + supplier) + r")\b"
    clauses = _activity_clauses(text)
    for line in clauses:
        if _NEGATIVE_ACTIVITY.search(line):
            continue
        candidate = line
        if role == "buyer":
            recipient = r"(?:qualified\s+)?(?:buyers?|importers?|purchasers?|wholesalers?|distributors?|retailers?)"
            candidate = re.sub(r"\b(?:to|for|serve|serving|help|with)\s+" + recipient
                               + r"(?:\s*(?:,\s*(?:and\s+)?|\band\s+|\bor\s+|&\s*)" + recipient + r")*\b",
                               "", line, flags=re.I)
        if all(re.search(r"\b" + re.escape(term) + r"(?:s|es)?\b", candidate, re.I) for term in terms) and re.search(role_pattern, candidate, re.I):
            return line.strip()[:320]
    # A company may describe rice imports and list the basmati variety separately.
    # Preserve both excerpts so the result makes this relationship reviewable.
    if terms == ["basmati", "rice"]:
        variety = next((line.strip() for line in clauses if not _NEGATIVE_ACTIVITY.search(line)
                        and re.search(r"\bbasmati\s+rice\b", line, re.I)), None)
        if variety:
            for line in clauses:
                if (_NEGATIVE_ACTIVITY.search(line) or not re.search(r"\brice\b", line, re.I)
                        or not re.search(role_pattern, line, re.I)):
                    continue
                if re.search(r"\b(?:we|our company|our business)\s+(?:(?:also|directly|primarily)\s+)?(?:"
                             + role_pattern + r")", line, re.I):
                    return (line.strip()[:160] + " | " + variety[:150])[:320]
    return None


def trade_lane_evidence(text: str, commodity: str | None, role: str, counterpart: str | None) -> str | None:
    """Find an explicit trade-direction mention near the commodity and role."""
    if not counterpart or not commodity:
        return None
    code = counterpart.upper()
    aliases = list(COUNTRY_NAMES.get(code) or ((COUNTRIES[code],) if code in COUNTRIES else ()))
    if code == "IN":
        aliases.append("Indian")
    if not aliases:
        return None
    names = "|".join(re.escape(name) for name in aliases)
    if role == "buyer":
        product = r"\s+".join(re.escape(word) for word in commodity.split())
        direction = rf"\b(?:from\s+(?:{names})|(?:{names})\s+(?:[\w-]+\s+){{0,3}}{product})\b"
    else:
        direction = rf"\b(?:to|into|for)\s+(?:{names})\b"
    for line in _activity_clauses(text):
        if re.search(direction, line, re.I) and product_evidence(line, commodity, role):
            return line.strip()[:320]
    return None


def requirement_search(goal: str) -> bool:
    """Recognize requests to discover postings, excluding draft requests."""
    return bool(re.search(r"\b(find|show|search|list|discover|recent|published)\b", goal, re.I)
                and re.search(r"\b(rfqs?|buying requirements?|purchase (?:inquiries|requirements)|"
                              r"procurement notices?|tenders?)\b", goal, re.I)
                and not re.search(r"\b(?:draft|write|prepare)\s+(?:an?\s+)?rfq\b", goal, re.I))


def _posting_url(raw: str) -> str:
    try:
        parts = urlsplit(raw)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            return ""
        query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                                 if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}))
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/") or "/", query, ""))
    except ValueError:
        return ""


def _posting_date(value: str | None) -> date | None:
    if not value:
        return None


    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def current_requirement_status(item: dict, now: datetime | None = None) -> str:
    """Reassess a saved observation without treating an old check as a live posting."""
    now = now or datetime.now(timezone.utc)
    published = _posting_date(item.get("published_at"))
    closing = _posting_date(item.get("closing_date"))
    if not item.get("original_page_checked") or not published or not closing or closing <= published:
        return "unknown"
    if closing < now.date():
        return "expired"
    try:
        checked = datetime.fromisoformat(str(item.get("checked_at")).replace("Z", "+00:00"))
        if checked.tzinfo is None:
            return "unknown"
        age = now - checked
    except (ValueError, TypeError):
        return "unknown"
    if (item.get("publication_state") == "open" and published <= now.date() < closing
            and timedelta(0) <= age <= timedelta(days=1)):
        return "active"
    return "unknown"


def _posting_field(text: str, labels: str) -> str | None:
    label = r"(?:" + labels + r")"
    # Accept common Markdown tables and definition lists as well as labeled lines.
    patterns = (
        r"(?im)^[ \t]*\|[ \t]*" + label + r"[ \t]*\|[ \t]*([^|\r\n]{1,200})",
        r"(?im)^[ \t]*(?:[-*#][ \t]*)?" + label + r"[ \t]*:[ \t]*([^\r\n]{1,200})",
        r"(?im)^[ \t]*(?:[-*#][ \t]*)?" + label + r"[ \t]*:?[ \t]*\r?\n[ \t]*([^\r\n:|]{1,200})\r?$",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = match.group(1).strip(" *\t")
            if value and not re.fullmatch(r"[-: ]+", value):
                return value
    return None


def extract_buying_requirements(pages: list[Any], *, commodity: str | None, filters: Any = None,
                                goal: str = "", today: date | None = None, contact_extractor: Any = None) -> list[dict]:
    """Extract only from fetched notice pages. Search snippets never establish an open RFQ."""
    now = datetime.combine(today, datetime.min.time(), timezone.utc) if today else datetime.now(timezone.utc)
    today = now.date()
    if hasattr(filters, "model_dump"):
        filters = filters.model_dump()
    filters = filters or {}
    recent = re.search(r"\blast\s+(\d{1,3})\s+days?\b", goal, re.I)
    published_from = filters.get("published_from")
    published_to = filters.get("published_to")
    if recent:
        days = max(1, min(365, int(recent.group(1))))
        published_from = max(published_from or date.min, today - timedelta(days=days - 1))
        published_to = min(published_to or today, today)
    result: list[dict] = []
    seen: set[str] = set()
    seen_references: set[tuple[str, str]] = set()
    for page in pages:
        if not page.ok:
            continue
        url = _posting_url(page.final_url or page.url)
        if not url or directory_source(url) or directory_source(page.url) or url in seen:
            continue
        text = re.sub(r"(?m)^\s*#{1,6}\s*", "", _public_page_text(page.content).replace("**", ""))
        title = str(page.metadata.get("title") or "").strip()[:200]
        if not title or not re.search(r"\b(?:rfq|request for quotation|invitation to bid|tender|procurement notice)\b",
                                      title, re.I):
            continue
        reference = _posting_field(text, r"rfq (?:no\.?|number|id)|tender (?:no\.?|number|id)|reference(?: number| no\.?)?")
        buyer = _posting_field(text, r"buyer(?: company| name)?|issuing authority|purchasing organization")
        item = _posting_field(text, r"commodity|product|item(?: description)?|goods required")
        if not item or not re.search(r"\b(?:required|requirement|purchase|procurement|quotation|tender|bid|rfq)\b", title + "\n" + text, re.I):
            continue
        if commodity and not all(re.search(r"\b" + re.escape(word) + r"s?\b", item, re.I)
                                 for word in commodity.split() if len(word) > 2):
            continue
        published = _posting_date(_posting_field(text, r"published(?: date| on)?|publication date|date published"))
        closing = _posting_date(_posting_field(text, r"closing(?: date| on)?|submission deadline|deadline|closes(?: on)?"))
        canonical_raw = str(page.metadata.get("canonical_url") or "")
        canonical = _posting_url(canonical_raw)
        issuer_value = _posting_field(text, r"buyer website|issuing website|official website") or ""
        issuer_url = re.search(r"https?://[^\s<>)]+", issuer_value)
        issuer_site = _posting_url(issuer_url.group(0) if issuer_url else "")
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        issuer_host = (urlsplit(issuer_site).hostname or "").removeprefix("www.") if issuer_site else ""
        issuer_page = bool(issuer_host and issuer_host == host)
        original = bool((not canonical_raw or canonical == url) and _posting_url(page.url) == url
                        and reference and buyer and issuer_page)
        reference_key = (str(buyer or "").casefold(), str(reference or "").casefold())
        if original and reference_key in seen_references:
            continue
        quantity_text = _posting_field(text, r"required quantity|quantity(?: required)?|volume")
        quantity = re.fullmatch(r"([\d,]+(?:\.\d+)?)\s*(kg|kilograms?|mt|metric tonnes?|tonnes?|t)\b",
                                quantity_text or "", re.I)
        amount = (float(quantity.group(1).replace(",", "")) if quantity and
                  re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", quantity.group(1))
                  and len(quantity.group(1)) <= 20 else None)
        if amount is not None and amount > 1e15:
            amount = None
        unit = quantity.group(2).lower() if quantity else None
        kg = amount * (1 if unit in ("kg", "kilogram", "kilograms") else 1000) if amount is not None else None
        buyer_country = _posting_field(text, r"buyer country")
        destination = _posting_field(text, r"delivery (?:country|destination)|destination country")
        def code(value: str | None) -> str | None:
            if not value:
                return None
            return next((k for k, name in COUNTRIES.items()
                         if value.strip().casefold() in {k.casefold(), name.casefold(),
                            *(n.casefold() for n in COUNTRY_NAMES.get(k, ())) }), None)
        buyer_code, destination_code = code(buyer_country), code(destination)
        if filters.get("buyer_country") and buyer_code != filters["buyer_country"]:
            continue
        if filters.get("destination_country") and destination_code != filters["destination_country"]:
            continue
        if filters.get("min_quantity_kg") and (kg is None or kg < filters["min_quantity_kg"]):
            continue
        if published_from and (not published or published < published_from):
            continue
        if published_to and (not published or published > published_to):
            continue
        if filters.get("closing_from") and (not closing or closing < filters["closing_from"]):
            continue
        if filters.get("closing_to") and (not closing or closing > filters["closing_to"]):
            continue
        contacts = []
        for contact in contact_extractor(text, url) if contact_extractor else []:
            if (contact.source_url != url or not contact.syntax_valid or contact.opt_out_status != "active"
                    or contact.contact_type not in {"email", "phone", "whatsapp"}):
                continue
            value = contact.normalized_value
            if contact.contact_type == "email":
                present = bool(value and re.search(r"(?<![\w.+-])" + re.escape(value) + r"(?![\w.-])", text, re.I))
            else:
                digits = re.sub(r"\D", "", value)
                present = len(digits) >= 7 and any(
                    re.sub(r"\D", "", candidate) == digits
                    for candidate in re.findall(r"\+?\d[\d \t().-]{5,}\d", text)
                )
            if present:
                contacts.append(contact)
        seen.add(url)
        if original:
            seen_references.add(reference_key)
        state_text = _posting_field(text, r"(?:posting |tender |rfq )?status") or ""
        publication_state = "open" if re.fullmatch(r"open|active|accepting (?:bids|quotations|responses)", state_text, re.I) else "unconfirmed"
        result.append({
            "id": sha256(url.encode()).hexdigest(), "title": title, "buyer": buyer,
            "commodity": item, "specifications": _posting_field(text, r"specifications?|grade"),
            "quantity": amount, "unit": unit, "buyer_country": buyer_code, "destination_country": destination_code,
            "published_at": published.isoformat() if published else None,
            "closing_date": closing.isoformat() if closing else None, "status": "unknown",
            "original_page_checked": original, "publication_state": publication_state,
            "source_identity_basis": "matching_published_issuer_host" if issuer_page else "unconfirmed",
            "reference": reference, "source_url": url,
            "checked_at": page.retrieved_at.isoformat(),
            "contacts": [{"type": c.contact_type, "value": c.normalized_value, "source_url": c.source_url}
                         for c in contacts],
            "evidence": {"title": title, "commodity": item, "reference": reference},
        })
        result[-1]["status"] = current_requirement_status(result[-1], now)
    return result
