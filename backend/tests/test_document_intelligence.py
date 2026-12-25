"""Synthetic document extraction and tenant workflow tests."""
import io
import secrets
import shutil
import subprocess
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.core.database import SessionLocal, get_admin_session, set_rls_context
from app.main import app
from app.models.document_intelligence import IntelligenceDocument
from app.services.ask_documents import retrieve_document_chunks
from app.services.document_intelligence import compare_fields, run_document_tick
from app.services.document_intelligence_extract import _ocr, extract_fields, extract_pages, validate_fields


def invoice_pdf(total="2500"):
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    lines = ["Invoice number: SYN-001", "Invoice date: 2026-01-10", "Seller: Synthetic Rice Mill",
             "Buyer: Synthetic UAE Buyer", "Commodity: Basmati rice", "Quantity: 10", "Unit: MT",
             "Unit price: 250", "Currency: USD", "Invoice total: " + total,
             "Item: Basmati rice | 10 | MT | 250 | USD | 2500"]
    for i, line in enumerate(lines):
        pdf.drawString(50, 750-i*22, line)
    pdf.save()
    return stream.getvalue()


def register(client):
    tag = secrets.token_hex(8)
    response = client.post("/api/v1/auth/register", json={"email": f"doc_{tag}@agrotest.example",
        "password": "SyntheticTest#2026", "full_name": "Synthetic Reviewer", "org_name": "Synthetic " + tag,
        "org_type": "buyer", "country_code": "IN"})
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_extraction_arithmetic_and_comparison():
    pages, notes = extract_pages(invoice_pdf(), ".pdf")
    assert not notes and pages[0]["page"] == 1
    data = extract_fields(pages)
    assert data["fields"]["total"]["value"] == "2500"
    assert validate_fields(data, "commercial_invoice") == []
    changed = extract_fields(extract_pages(invoice_pdf("3000"), ".pdf")[0])
    assert any("differs" in w for w in validate_fields(changed, "commercial_invoice"))
    assert next(x for x in compare_fields(data, changed) if x["field"] == "total")["status"] == "different"
    assert validate_fields({"fields": {}, "line_items": []}, "commercial_invoice")
    invalid = {"fields": {"quantity": {"value": "-1"}, "currency": {"value": "invalid"}},
               "line_items": [{"quantity": "abc", "unit_price": "2", "total": "4"}]}
    assert len(validate_fields(invalid, "packing_list")) == 3
    unsafe = {"fields": {"total": {"value": "1e9999999"}, "invoice_date": {"value": "2026-02-30"}}}
    assert len(validate_fields(unsafe, "packing_list")) == 2


def test_ocr_word_locations_and_failure():
    tsv = (b"level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\ttext\n"
           b"5\t1\t1\t1\t10\t20\t50\t12\tInvoice\n"
           b"5\t1\t1\t1\t65\t20\t20\t12\t001\n")
    with patch("app.services.document_intelligence_extract.shutil.which", return_value="tesseract"), \
         patch("app.services.document_intelligence_extract.subprocess.run",
               return_value=subprocess.CompletedProcess([], 0, tsv, b"")):
        text, note, locations = _ocr(b"synthetic image")
    assert text == "Invoice 001" and note is None
    assert locations[0]["words"][1]["left"] == 65


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="Local PDF renderer is not installed")
def test_scanned_pdf_uses_local_ocr():
    image = Image.new("RGB", (800, 180), "white")
    ImageDraw.Draw(image).text((30, 30), "Invoice number: SYN-001", fill="black")
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawImage(ImageReader(image), 30, 500, width=500, height=112)
    pdf.save()
    with patch("app.services.document_intelligence_extract._ocr",
               return_value=("Invoice number: SYN-001", None, [])) as ocr:
        pages, notes = extract_pages(stream.getvalue(), ".pdf")
    assert ocr.call_args.args[0].startswith(b"\x89PNG")
    assert pages[0]["method"] == "ocr" and "SYN-001" in pages[0]["text"] and not notes


def test_ocr_unavailable_is_explicit():
    image = io.BytesIO()
    Image.new("RGB", (400, 100), "white").save(image, "PNG")
    with patch("app.services.document_intelligence_extract.shutil.which", return_value=None):
        pages, notes = extract_pages(image.getvalue(), ".png")
    assert not pages[0]["text"] and any("OCR" in n for n in notes)


def test_invoice_with_multiple_lines_validates_totals():
    pages = [{"page": 1, "text": "Invoice number: SYN-1\nInvoice date: 2026-01-01\n"
              "Seller: Synthetic A\nBuyer: Synthetic B\nCurrency: USD\nInvoice total: 500\n"
              "Item: Rice | 1 | MT | 200 | USD | 200\nItem: Rice | 2 | MT | 150 | USD | 300"}]
    extracted = extract_fields(pages)
    assert not validate_fields(extracted, "commercial_invoice")
    extracted["line_items"][1]["total"] = "350"
    assert any("differs" in w for w in validate_fields(extracted, "commercial_invoice"))


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Local Tesseract is not installed")
def test_local_ocr_image():
    image = Image.new("RGB", (1000, 200), "white")
    ImageDraw.Draw(image).text((30, 30), "Invoice number: SYN-001",
                               font=ImageFont.load_default(size=44), fill="black")
    stream = io.BytesIO()
    image.save(stream, "PNG")
    pages, _ = extract_pages(stream.getvalue(), ".png")
    assert "SYN-001" in pages[0]["text"]


def test_private_review_and_ask_workflow():
    with TestClient(app) as client:
        owner, outsider = register(client), register(client)
        base = "/api/v1/document-intelligence"
        assert client.get(base).status_code == 401
        assert client.post(base, headers=owner, data={"kind": "commercial_invoice"},
                           files={"file": ("fake.pdf", b"not a pdf", "application/pdf")}).status_code == 422
        def upload(total):
            r = client.post(base, headers=owner, data={"kind": "commercial_invoice"},
                            files={"file": ("synthetic.pdf", invoice_pdf(total), "application/pdf")})
            assert r.status_code == 201, r.text
            return r.json()["id"]
        a, b = upload("2500"), upload("3000")
        assert client.get(base + "/" + a, headers=outsider).status_code == 404
        assert client.get(base + "/" + a + "/original", headers=outsider).status_code == 404
        assert run_document_tick() and run_document_tick()
        url = base + "/" + a
        detail = client.get(url, headers=owner).json()
        assert detail["status"] == "ready_for_review", detail
        assert client.get(base + "/compare/" + a + "/" + b, headers=owner).status_code == 200
        assert client.get(base + "/compare/" + a + "/" + b, headers=outsider).status_code == 404
        values = {k: v["value"] for k, v in detail["extracted"]["fields"].items()}
        line = {k: v for k, v in detail["extracted"]["line_items"][0].items() if k not in {"page", "original"}}
        body = {"version": detail["version"], "values": values, "decision": "approved", "confirm": True,
                "line_items": [{**line, "source_index": "0"}]}
        assert client.put(url + "/review", headers=outsider, json=body).status_code == 404
        assert client.put(url + "/review", headers=owner, json={**body, "confirm": False}).status_code == 422
        reviewed = client.put(url + "/review", headers=owner, json=body)
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["reviewed"]["line_items"][0]["page"] == 1
        assert client.put(url + "/review", headers=owner, json=body).status_code == 409
        rfq = client.post("/api/v1/rfqs", headers=owner, json={"confirmed": True, "title": "Synthetic rice",
            "category_slug": "rice", "hs_code": "100630", "quantity": 10, "unit": "mt",
            "destination_country": "AE", "is_public_to_suppliers": False})
        assert rfq.status_code == 201, rfq.text
        link = {"record_type": "rfq", "record_id": rfq.json()["id"], "confirm": False}
        assert client.post(url + "/link", headers=owner, json=link).status_code == 200
        assert client.post(url + "/link", headers=outsider, json=link).status_code == 404
        assert client.post(url + "/link", headers=owner, json={**link, "confirm": True}).status_code == 200
        assert client.post(url + "/link", headers=owner, json={**link, "confirm": True}).status_code == 409
        assert len(client.get(url + "/links", headers=owner).json()) == 1
        for fmt in ("csv", "json", "pdf"):
            exported = client.get(url + "/export?format=" + fmt, headers=owner)
            assert exported.status_code == 200
            assert client.get(url + "/export?format=" + fmt, headers=outsider).status_code == 404
            if fmt == "pdf":
                assert len(PdfReader(io.BytesIO(exported.content)).pages) >= 1
        indexed = client.post(url + "/ask", headers=owner)
        assert indexed.status_code == 200, indexed.text
        ask_id = indexed.json()["document_id"]
        assert client.post("/api/ask/documents/" + ask_id + "/reindex", headers=owner).status_code == 403
        chunks = client.get("/api/ask/documents/" + ask_id + "/chunks", headers=owner)
        assert chunks.status_code == 200 and "Basmati" in chunks.text
        assert client.get("/api/ask/documents/" + ask_id + "/chunks", headers=outsider).status_code == 404
        with get_admin_session() as admin:
            document = admin.get(IntelligenceDocument, uuid.UUID(a))
            org_id, user_id = document.organization_id, document.owner_id
        with SessionLocal() as db:
            set_rls_context(db, org_id=org_id, user_id=user_id, role="buyer", bypass=False)
            matches = retrieve_document_chunks(db, organization_id=org_id, document_ids=[uuid.UUID(ask_id)],
                                               query="Basmati rice quantity")
            assert matches and "Basmati" in matches[0].content and matches[0].page_number == 1
        assert client.delete(url + "?confirm=true", headers=owner).status_code == 204
        assert client.get("/api/ask/documents/" + ask_id + "/chunks", headers=owner).status_code == 404
        with SessionLocal() as db:
            set_rls_context(db, org_id=org_id, user_id=user_id, role="buyer", bypass=False)
            assert not retrieve_document_chunks(db, organization_id=org_id, document_ids=[uuid.UUID(ask_id)],
                                                query="Basmati rice quantity")
