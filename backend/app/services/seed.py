"""Idempotent, clearly-labeled isolated demo fixtures (is_demo=True)."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import set_rls_context
from app.core.security import hash_password
from app.models import (
    RFQ,
    Company,
    InquiryThread,
    Membership,
    Message,
    OrderRecord,
    Organization,
    OrgQuota,
    Product,
    Quote,
    ShipmentDocumentStatus,
    TradeObservation,
    User,
    VerificationRecord,
)


def seed_demo_data(db: Session) -> dict[str, int]:
    """Populate clearly isolated is_demo=True marketplace fixtures if not already present."""
    settings = get_settings()
    if settings.APP_ENV.strip().lower() == "production":
        return {"status": 0, "seeded_orgs": 0}

    demo_password = settings.DEMO_SEED_PASSWORD.strip() or secrets.token_urlsafe(24)
    if len(demo_password) < 16:
        raise RuntimeError("DEMO_SEED_PASSWORD must be at least 16 characters in local/staging environments.")

    set_rls_context(db, bypass=True)

    existing_demo = db.query(Organization).filter(Organization.slug == "deccan-agro-exports-demo").first()
    if existing_demo is not None:
        db.query(User).filter(User.is_demo.is_(True)).update(
            {User.password_hash: hash_password(demo_password)}, synchronize_session=False
        )
        db.commit()
        return {"status": 0, "seeded_orgs": 0}

    demo_pw = hash_password(demo_password)

    # 1. Demo India Supplier 1: Basmati & Grains
    org_sup1 = Organization(
        name="Deccan Harvest Agro Exports Pvt Ltd (Demo)",
        slug="deccan-agro-exports-demo",
        org_type="supplier",
        country="IN",
        state="Punjab",
        city="Amritsar",
        is_demo=True,
    )
    # 2. Demo India Supplier 2: Spices & Oilseeds
    org_sup2 = Organization(
        name="Malabar Spice & Sesame Co-op (Demo)",
        slug="malabar-spice-coop-demo",
        org_type="supplier",
        country="IN",
        state="Gujarat",
        city="Unjha",
        is_demo=True,
    )
    # 3. Demo International Buyer: UAE Food Importer
    org_buy1 = Organization(
        name="Al-Noor Global Foods Trading LLC (Demo)",
        slug="alnoor-foods-uae-demo",
        org_type="buyer",
        country="AE",
        state="Dubai",
        city="Dubai",
        is_demo=True,
    )
    # 4. Demo Platform Admin / Moderator Org
    org_admin = Organization(
        name="AGROVERSE Compliance Ops (Demo)",
        slug="agroverse-ops-demo",
        org_type="both",
        country="IN",
        state="Delhi",
        city="New Delhi",
        is_demo=True,
    )
    db.add_all([org_sup1, org_sup2, org_buy1, org_admin])
    db.flush()

    for org in (org_sup1, org_sup2, org_buy1, org_admin):
        db.add(OrgQuota(organization_id=org.id))

    u_sup1 = User(
        email="supplier.demo@agroverse.example",
        password_hash=demo_pw,
        full_name="Rajesh Sharma (Demo Supplier)",
        is_active=True,
        is_verified_email=True,
        is_demo=True,
    )
    u_sup2 = User(
        email="spices.demo@agroverse.example",
        password_hash=demo_pw,
        full_name="Meera Patel (Demo Supplier)",
        is_active=True,
        is_verified_email=True,
        is_demo=True,
    )
    u_buy1 = User(
        email="buyer.demo@agroverse.example",
        password_hash=demo_pw,
        full_name="Tariq Al-Mansoor (Demo Buyer)",
        is_active=True,
        is_verified_email=True,
        is_demo=True,
    )
    u_admin = User(
        email="admin.demo@agroverse.example",
        password_hash=demo_pw,
        full_name="Priya Nair (Demo Admin)",
        is_active=True,
        is_verified_email=True,
        is_demo=True,
    )
    db.add_all([u_sup1, u_sup2, u_buy1, u_admin])
    db.flush()

    db.add_all(
        [
            Membership(user_id=u_sup1.id, organization_id=org_sup1.id, role="supplier", is_primary=True),
            Membership(user_id=u_sup2.id, organization_id=org_sup2.id, role="supplier", is_primary=True),
            Membership(user_id=u_buy1.id, organization_id=org_buy1.id, role="buyer", is_primary=True),
            Membership(user_id=u_admin.id, organization_id=org_admin.id, role="admin", is_primary=True),
        ]
    )

    comp_sup1 = Company(
        organization_id=org_sup1.id,
        legal_name="Deccan Harvest Agro Exports Pvt Ltd (Demo)",
        display_name="Deccan Harvest Agro Exports [DEMO]",
        company_type="supplier",
        country="IN",
        state_province="Punjab",
        city="Amritsar",
        description="Demo India-first bulk Basmati rice, wheat, and pulse exporter.",
        primary_categories=["rice", "grains", "pulses"],
        export_markets=["AE", "SA", "GB", "US", "SG"],
        public_contact_email="trade-desk@deccan-demo.invalid",
        show_contact_publicly=True,
        iec_number="DEMO-IEC-0519001234",
        apeda_rcmc_number="DEMO-APEDA-119201",
        verification_status="verified",
        moderation_status="approved",
        is_demo=True,
    )
    comp_sup2 = Company(
        organization_id=org_sup2.id,
        legal_name="Malabar Spice & Sesame Co-op (Demo)",
        display_name="Malabar Spice & Sesame Co-op [DEMO]",
        company_type="supplier",
        country="IN",
        state_province="Gujarat",
        city="Unjha",
        description="Demo bulk exporter of cumin seeds, turmeric fingers, hulled sesame, and groundnuts.",
        primary_categories=["spices", "oilseeds", "nuts"],
        export_markets=["DE", "NL", "US", "AE", "JP"],
        show_contact_publicly=False,
        iec_number="DEMO-IEC-0814005678",
        verification_status="pending",
        moderation_status="approved",
        is_demo=True,
    )
    comp_buy1 = Company(
        organization_id=org_buy1.id,
        legal_name="Al-Noor Global Foods Trading LLC (Demo)",
        display_name="Al-Noor Global Foods [DEMO]",
        company_type="buyer",
        country="AE",
        state_province="Dubai",
        city="Dubai",
        description="Demo GCC agricultural bulk importer sourcing Indian rice, spices, and pulses.",
        primary_categories=["rice", "spices", "pulses", "fruits"],
        export_markets=["AE", "OM", "QA"],
        show_contact_publicly=False,
        verification_status="verified",
        moderation_status="approved",
        is_demo=True,
    )
    db.add_all([comp_sup1, comp_sup2, comp_buy1])
    db.flush()

    db.add_all(
        [
            VerificationRecord(
                company_id=comp_sup1.id,
                organization_id=org_sup1.id,
                verification_type="APEDA_ERCMC",
                identifier_value="DEMO-APEDA-119201",
                source_name="APEDA e-RCMC Demo Fixture",
                source_url="https://apeda.gov.in/",
                verification_scope="Scheduled agricultural products exporter registration (DEMO ONLY)",
                status="verified",
                reviewer_user_id=u_admin.id,
                review_notes="Sample demo fixture record — not a live government registry lookup.",
                verified_at=datetime.now(timezone.utc),
                is_demo=True,
            ),
            VerificationRecord(
                company_id=comp_sup2.id,
                organization_id=org_sup2.id,
                verification_type="IEC_DGFT",
                identifier_value="DEMO-IEC-0814005678",
                source_name="DGFT IEC Demo Fixture",
                source_url="https://www.dgft.gov.in/",
                verification_scope="Pending manual compliance review (DEMO ONLY)",
                status="pending",
                is_demo=True,
            ),
        ]
    )

    p1 = Product(
        company_id=comp_sup1.id,
        organization_id=org_sup1.id,
        title="1121 Sella Basmati Rice - Aged 24 Months [DEMO]",
        slug="1121-sella-basmati-rice-demo",
        category_slug="rice",
        hs_code="100630",
        variety_grade="1121 Golden Sella, 8.35mm avg grain",
        description="Sortex cleaned export-grade Indian 1121 Sella Basmati rice in 25kg/50kg PP bags.",
        origin_country="IN",
        origin_state="Punjab",
        destination_markets=["AE", "SA", "GB", "US"],
        moq=Decimal("25.000"),
        unit="mt",
        price_min_usd=Decimal("980.00"),
        price_max_usd=Decimal("1080.00"),
        availability_status="in_stock",
        harvest_season="Kharif (Oct-Nov)",
        packaging_details="25kg / 50kg PP woven or jute bags",
        certifications=["APEDA-Demo", "ISO-22000-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    p2 = Product(
        company_id=comp_sup1.id,
        organization_id=org_sup1.id,
        title="Kabuli Chickpeas 42-44 Count Export Grade [DEMO]",
        slug="kabuli-chickpeas-42-44-demo",
        category_slug="pulses",
        hs_code="071320",
        variety_grade="42-44 counts/oz, 99% purity",
        description="Machine cleaned Kabuli chickpeas suitable for Middle East and European importers.",
        origin_country="IN",
        origin_state="Madhya Pradesh",
        destination_markets=["AE", "TR", "GB"],
        moq=Decimal("20.000"),
        unit="mt",
        price_min_usd=Decimal("1120.00"),
        price_max_usd=Decimal("1210.00"),
        availability_status="in_stock",
        harvest_season="Rabi (Feb-Apr)",
        packaging_details="50kg new PP bags",
        certifications=["Phytosanitary-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    p3 = Product(
        company_id=comp_sup2.id,
        organization_id=org_sup2.id,
        title="Unjha Cumin Seeds Europe Quality 99.5% [DEMO]",
        slug="unjha-cumin-seeds-995-demo",
        category_slug="spices",
        hs_code="090931",
        variety_grade="Singapore/Europe 99.5% machine cleaned",
        description="High-volatile-oil Indian cumin seeds sourced directly from Unjha mandi.",
        origin_country="IN",
        origin_state="Gujarat",
        destination_markets=["DE", "NL", "US", "AE"],
        moq=Decimal("5.000"),
        unit="mt",
        price_min_usd=Decimal("2850.00"),
        price_max_usd=Decimal("3150.00"),
        availability_status="in_stock",
        harvest_season="Feb-Apr",
        packaging_details="25kg multi-wall kraft paper bags",
        certifications=["Spices-Board-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    p4 = Product(
        company_id=comp_sup2.id,
        organization_id=org_sup2.id,
        title="Hulled White Sesame Seeds 99.95% Sortex [DEMO]",
        slug="hulled-white-sesame-9995-demo",
        category_slug="oilseeds",
        hs_code="120740",
        variety_grade="99.95% auto-sortex hulled",
        description="Export quality white sesame seeds for bakery and tahini processors.",
        origin_country="IN",
        origin_state="Gujarat",
        destination_markets=["JP", "DE", "US", "KR"],
        moq=Decimal("18.000"),
        unit="mt",
        price_min_usd=Decimal("1780.00"),
        price_max_usd=Decimal("1920.00"),
        availability_status="seasonal",
        harvest_season="Oct-Dec & Apr-May",
        packaging_details="25kg paper/PP bags",
        certifications=["FSSAI-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    p5 = Product(
        company_id=comp_sup1.id,
        organization_id=org_sup1.id,
        title="Alphonso Mango Pulp & Fresh Grade-A [DEMO]",
        slug="alphonso-mango-fresh-demo",
        category_slug="fruits",
        hs_code="080450",
        variety_grade="Ratnagiri Grade-A Export",
        description="Hot-water treated export mangoes packed in ventilated corrugated cartons.",
        origin_country="IN",
        origin_state="Maharashtra",
        destination_markets=["AE", "GB", "SG"],
        moq=Decimal("2.000"),
        unit="mt",
        price_min_usd=Decimal("2100.00"),
        price_max_usd=Decimal("2500.00"),
        availability_status="seasonal",
        harvest_season="Apr-Jun",
        packaging_details="3.5kg / 5kg ventilated export cartons",
        certifications=["GlobalGAP-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    p6 = Product(
        company_id=comp_sup2.id,
        organization_id=org_sup2.id,
        title="W320 Whole Cashew Kernels Vacuum Packed [DEMO]",
        slug="w320-cashew-kernels-demo",
        category_slug="nuts",
        hs_code="080132",
        variety_grade="W320 White Wholes",
        description="2x10kg nitrogen-flushed vacuum tins in master cartons.",
        origin_country="IN",
        origin_state="Kerala",
        destination_markets=["US", "NL", "AE", "JP"],
        moq=Decimal("1.000"),
        unit="mt",
        price_min_usd=Decimal("6400.00"),
        price_max_usd=Decimal("6900.00"),
        availability_status="in_stock",
        harvest_season="Year-round processing",
        packaging_details="22.68kg (50 lb) cartons with 2 vacuum tins",
        certifications=["CEPCI-Demo"],
        moderation_status="approved",
        is_demo=True,
    )
    db.add_all([p1, p2, p3, p4, p5, p6])
    db.flush()

    rfq1 = RFQ(
        buyer_org_id=org_buy1.id,
        buyer_user_id=u_buy1.id,
        title="Need 100 MT 1121 Sella Basmati Rice CIF Jebel Ali [DEMO]",
        category_slug="rice",
        hs_code="100630",
        description="Looking for 25kg non-woven bags, moisture <12.5%, pre-shipment SGS inspection.",
        quantity=Decimal("100.000"),
        unit="mt",
        target_price_usd=Decimal("1020.00"),
        origin_country_preference="IN",
        destination_country="AE",
        incoterm="CIF",
        delivery_timeline="Within 25 days of confirmation",
        status="quoted",
        is_public_to_suppliers=True,
        is_demo=True,
    )
    db.add(rfq1)
    db.flush()

    q1 = Quote(
        rfq_id=rfq1.id,
        supplier_org_id=org_sup1.id,
        supplier_company_id=comp_sup1.id,
        supplier_user_id=u_sup1.id,
        product_id=p1.id,
        unit_price_usd=Decimal("1015.00"),
        quantity_offered=Decimal("100.000"),
        unit="mt",
        moq_offered=Decimal("25.000"),
        incoterm="CIF",
        lead_time_days=18,
        notes="Includes APEDA phytosanitary certificate & Mundra/Nhava Sheva loading (DEMO).",
        status="accepted",
        is_demo=True,
    )
    db.add(q1)
    db.flush()

    thread1 = InquiryThread(
        subject="1121 Basmati Rice CIF Jebel Ali Packaging Specs [DEMO]",
        buyer_org_id=org_buy1.id,
        supplier_org_id=org_sup1.id,
        rfq_id=rfq1.id,
        product_id=p1.id,
        status="open",
        is_demo=True,
    )
    db.add(thread1)
    db.flush()

    db.add(
        Message(
            thread_id=thread1.id,
            sender_user_id=u_buy1.id,
            sender_org_id=org_buy1.id,
            body="Please confirm whether private-label 25kg BOPP bags are available for this 100 MT shipment. [DEMO]",
            is_demo=True,
        )
    )

    order1 = OrderRecord(
        order_number="AGV-DEMO-2026-0001",
        rfq_id=rfq1.id,
        quote_id=q1.id,
        buyer_org_id=org_buy1.id,
        supplier_org_id=org_sup1.id,
        product_title="1121 Sella Basmati Rice - Aged 24 Months [DEMO]",
        category_slug="rice",
        quantity=Decimal("100.000"),
        unit="mt",
        agreed_unit_price_usd=Decimal("1015.00"),
        agreed_total_usd=Decimal("101500.00"),
        incoterm="CIF",
        payment_terms_note="Offline CAD/LC via bank (AGROVERSE AI does not process payments or escrow)",
        status="docs_pending",
        is_live_payment_enabled=False,
        is_demo=True,
    )
    db.add(order1)
    db.flush()

    db.add(
        ShipmentDocumentStatus(
            order_id=order1.id,
            record_type="document",
            doc_or_milestone_name="Phytosanitary Certificate & Certificate of Origin [DEMO]",
            status="pending",
            reference_note="Manual milestone tracking only — no live customs/freight API connected.",
            updated_by_user_id=u_sup1.id,
        )
    )

    # Public aggregate trade observations (reference fixtures with provenance)
    db.add_all(
        [
            TradeObservation(
                source_id="un_comtrade",
                source_name="UN_COMTRADE",
                dataset_id="demo-seed-uncomtrade",
                observation_type="aggregate_trade_flow",
                commodity_name="Semi-milled or wholly milled rice (HS 100630)",
                category_slug="rice",
                hs_code="100630",
                reporter_country="IN",
                partner_country="AE",
                trade_value_usd=Decimal("425000000.00"),
                quantity_mt=Decimal("410000.000"),
                quantity_unit="MT",
                period_label="2025",
                trade_flow="export",
                license_terms="UN Comtrade public aggregate preview (statistical flow only; not company leads)",
                license_name="UN Comtrade Terms of Use (Public Data / API Subscription Key)",
                provenance_url="https://comtradeplus.un.org/",
                is_public_aggregate=True,
                is_demo=True,
                raw_payload={"is_demo_reference": True},
            ),
            TradeObservation(
                source_id="faostat",
                source_name="FAOSTAT",
                dataset_id="demo-seed-faostat",
                observation_type="aggregate_trade_flow",
                commodity_name="Cumin & Spices aggregate export benchmark (HS 090931)",
                category_slug="spices",
                hs_code="090931",
                reporter_country="IN",
                partner_country="WORLD",
                trade_value_usd=Decimal("560000000.00"),
                quantity_mt=Decimal("185000.000"),
                quantity_unit="MT",
                period_label="2024",
                trade_flow="export",
                license_terms="FAOSTAT Open Data CC BY-NC-SA 3.0 IGO (aggregate statistics only)",
                license_name="CC BY-NC-SA 3.0 IGO (FAO Statistical Data License)",
                provenance_url="https://www.fao.org/faostat/",
                is_public_aggregate=True,
                is_demo=True,
                raw_payload={"is_demo_reference": True},
            ),
        ]
    )

    db.commit()
    return {"status": 1, "seeded_orgs": 4}
