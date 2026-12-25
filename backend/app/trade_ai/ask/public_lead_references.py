"""Manually reviewed public business pages, captured at date granularity.

These are reference snapshots, never live verification or evidence of an open RFQ.
Refresh the source and date together after reviewing the company's own page.
No Maps data is stored here.
"""

from datetime import datetime, timezone

from .schemas import BuyerActivityStatus, ContactObservation, DiscoveredCompanyProfile, FieldEvidence

CHECKED = datetime(2026, 12, 21, tzinfo=timezone.utc)

# Candidate URLs only. The live research path must fetch and validate each page.
# This source was observed in the public Phase 5 research probe on 2026-12-22.
DISCOVERY_SEEDS = (
    ("basmati rice", "AE", "buyer", "Shivam General Trading LLC",
     "https://www.shivamuniversal.com/index.html"),
    # Candidate websites found in public search on 2026-12-22. These are never
    # returned as leads without a fresh identity, location, product and contact check.
    ("basmati rice", "AE", "buyer", "Pavit General Trading LLC", "https://www.pavitgroup.com/"),
    ("basmati rice", "AE", "buyer", "GLR International FZCO", "https://www.glrinternationaltrade.com/rice.php"),
    ("basmati rice", "AE", "buyer", "Ceekey Trading LLC", "https://ceekeytrading.com/"),
    ("basmati rice", "AE", "buyer", "Green And White Foodstuff Trading LLC", "https://www.grfoodstuff.com/about"),
    ("basmati rice", "AE", "buyer", "Zain Foodstuff Trading LLC", "https://zaindxb.com/"),
    ("basmati rice", "AE", "buyer", "Golden Rise Trading LLC", "https://goldenrisetrading.com/"),
    ("basmati rice", "AE", "buyer", "AKLM Foodstuff Trading Co LLC", "https://alkmfoodstufftrading.com/rice/"),
    ("basmati rice", "AE", "buyer", "Umai Star General Trading LLC", "https://www.umaistar.com/rice.html"),
    ("basmati rice", "AE", "buyer", "Arham Foodstuff", "https://arhamfoodstuff.com/arshman-rice-2/"),
    ("basmati rice", "AE", "buyer", "HSP International Foodstuff Trading L.L.C", "https://hspintl.com/rice/"),
    ("basmati rice", "AE", "buyer", "Al Arz Al Dhahbi Foodstuff Trading LLC", "https://alarzaldhahbi.com/contact-us/"),
    ("basmati rice", "AE", "buyer", "Dhirani Foodstuff Co LLC", "https://dhirani.ae/"),
    ("basmati rice", "AE", "buyer", "FNBS Foodstuff Trading LLC", "https://www.indoglobaltrading.com/"),
    ("basmati rice", "AE", "buyer", "Eastern Farms LLC", "https://easternfarmsllc.com/"),
    ("basmati rice", "AE", "buyer", "Tariq Al Harir Trading", "https://tariqalharirtrading.com/"),
    ("basmati rice", "AE", "buyer", "Prime Intra General Trading LLC", "https://primeintra.com/"),
    ("basmati rice", "AE", "buyer", "Absolute Trading LLC", "https://absolutetradingworld.com/"),
)


def public_discovery_seeds(commodity: str | None, country: str | None, role: str) -> list[tuple[str, str]]:
    """Return previously observed candidate URLs for fresh verification."""
    return [(name, url) for product, market, kind, name, url in DISCOVERY_SEEDS
            if (commodity or "").casefold() == product and country == market and role == kind]

# The short excerpts below are from the linked company pages.
REFERENCES = (
    {
        "name": "Al Arz Al Dhahbi Foodstuff Trading LLC", "website": "https://alarzaldhahbi.com/",
        "role": "supplier",
        "source": "https://alarzaldhahbi.com/contact-us/",
        "identity": "Al Arz Al Dhahbi Foodstuff Trading LLC", "location": "Office – Rigga Business Centre, Al Rigga Road [ Near IBIS Hotel ] Dubai, United Arab Emirates.",
        "product": "Basmati And Non Basmatirice", "product_context": "Wholesale RIce And Spices Supplier in dubai UAE",
        "email": "info@alarzaldhahbi.com", "phone": "+971552246227",
        "contact_text": "Email: info@alarzaldhahbi.com\nMobile: +971 55 2246227",
    },
    {
        "name": "Pavit General Trading LLC", "website": "https://www.pavitgroup.com/",
        "role": "buyer",
        "source": "https://www.pavitgroup.com/contact-us", "product_source": "https://www.pavitgroup.com/",
        "identity": "Pavit General Trading LLC", "location": "Al Khor St, DeiraAl Ras, Dubai, United Arab Emirates",
        "product": "over 30 different varieties of rice in 70 different packings which are being imported from india, pakistan and thailand",
        "product_name": "basmati rice", "product_context": "THE FINEST BASMATI RICE IN THE WORLD",
        "email": "pavitdxb@eim.ae", "phone": "+97142561701",
        "contact_text": "Email : pavitdxb@eim.ae\nCustomer Care : +971 4 2561701",
    },
    {
        "name": "Ayman Tarafa Foodstuff Trading L.L.C.", "website": "https://tarafate.com/", "source": "https://tarafate.com/",
        "role": "unknown",  # Wholesale activity alone does not establish a trading role for rice.
        "identity": "Tarafate (Tarafa Trading, legally Ayman Tarafa Foodstuff Trading L.L.C.)",
        "location": "wholesale foodstuff trading company with operations in Dubai and Syria",
        "product": "Indian Basmati Rice", "email": "info@tarafate.com", "phone": "+971508841771",
        "contact_text": "Email: info@tarafate.com\nPhone: +971 50 884 1771",
    },
    {
        "name": "GLR International FZCO", "website": "https://www.glrinternationaltrade.com/",
        "role": "buyer",
        "source": "https://www.glrinternationaltrade.com/rice.php",
        "identity": "GLR INTERNATIONAL FZCO", "location": "Address: UNIT 2W MO52, PO BOX 491 Dubai Airport Freezone Authoruty (DAFZA), DUBAI, UAE",
        "product": "import and export of high-quality rice varieties",
        "product_name": "basmati rice", "product_context": "Basmati and non-Basmati rice from trusted suppliers across India",
        "email": "info@glrinternational.com", "phone": "+971523567660",
        "contact_text": "Mail: info@glrinternational.com\nPhone: +971 523567660",
    },
)


def reference_profiles(commodity: str | None, countries: list[str], role: str) -> list[DiscoveredCompanyProfile]:
    """Return only the explicitly covered market. Never infer open buying demand."""
    if (commodity or "").lower() not in {"basmati", "basmati rice", "rice"} or role not in {"buyer", "supplier"}:
        return []
    if {c.upper() for c in countries} != {"AE"}:
        return []
    result = []
    for ref in REFERENCES:
        if ref["role"] != role:
            continue
        source = ref["source"]

        def evidence(field: str, value: str, excerpt: str, url: str = source) -> FieldEvidence:
            return FieldEvidence(field_name=field, field_value=value, source_url=url,
                                 source_type="public_web", provider_name="curated_public_reference",
                                 excerpt=excerpt, retrieved_at=CHECKED,
                                 limitations="Dated public reference snapshot. Recheck the source before contacting.")

        product = ref.get("product_name", "basmati rice")
        product_excerpt = ref["product"] + "\n" + ref.get("product_context", "")
        # Explicitly preserve the source's wording, including role and location.
        proofs = [evidence("legal_name", ref["name"], ref["identity"]),
                  evidence("country_code", "AE", ref["location"]),
                  evidence("product", product, product_excerpt, ref.get("product_source", source)),
                  evidence("company_type", role, product_excerpt, ref.get("product_source", source)),
                  evidence("business_email", ref["email"], ref["contact_text"]),
                  evidence("business_phone", ref["phone"], ref["contact_text"])]
        contacts = [ContactObservation(contact_type=kind, normalized_value=ref[kind], source_url=source,
                                       retrieved_at=CHECKED, notes="Published on the linked company page; ownership and delivery unverified.")
                    for kind in ("email", "phone")]
        result.append(DiscoveredCompanyProfile(
            legal_name=ref["name"], website=ref["website"], country_code="AE", city="Dubai",
            company_type=role, buyer_activity_status=BuyerActivityStatus.POTENTIAL if role == "buyer" else BuyerActivityStatus.UNKNOWN,
            categories=["basmati rice"], contacts=contacts, evidences=proofs,
        ))
    return result


def published_reference_contact(contact: ContactObservation, evidence: list[FieldEvidence]) -> bool:
    """Allow an explicitly recorded public business address, including a hosted mailbox.

    The value and source must match the reviewed snapshot exactly.
    """
    if contact.opt_out_status != "active" or not contact.syntax_valid or contact.retrieved_at != CHECKED:
        return False
    return any(
        ref["source"] == contact.source_url and ref.get(contact.contact_type) == contact.normalized_value
        and any(e.provider_name == "curated_public_reference" and e.source_type == "public_web"
                and e.source_url == ref["source"] and e.field_name == "legal_name"
                and e.field_value == ref["name"] and e.excerpt == ref["identity"]
                and e.retrieved_at == CHECKED and not e.is_conflicting for e in evidence)
        and any(e.provider_name == "curated_public_reference" and e.source_type == "public_web"
                and e.source_url == contact.source_url and e.field_name == "business_" + contact.contact_type
                and e.field_value == contact.normalized_value and not e.is_conflicting
                and e.excerpt == ref["contact_text"] and e.retrieved_at == CHECKED for e in evidence)
        for ref in REFERENCES
    )


def reference_product_supported(evidence: FieldEvidence, commodity: str | None) -> bool:
    """Match a reviewed snapshot without treating it as a current purchase notice."""
    if (evidence.provider_name != "curated_public_reference" or evidence.source_type != "public_web"
            or evidence.is_conflicting or evidence.field_name != "product" or evidence.retrieved_at != CHECKED):
        return False
    if (commodity or "").lower() not in {"rice", "basmati", "basmati rice"}:
        return False
    return any(
        evidence.source_url == ref.get("product_source", ref["source"])
        and evidence.field_value == ref.get("product_name", "basmati rice")
        and evidence.excerpt == ref["product"] + "\n" + ref.get("product_context", "")
        for ref in REFERENCES
    )
