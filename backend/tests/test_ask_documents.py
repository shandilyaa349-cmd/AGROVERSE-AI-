from __future__ import annotations

import io
import uuid
from types import SimpleNamespace

import pytest
from reportlab.pdfgen import canvas

from app.models.ask import AskDocumentChunk
from app.models.document_intelligence import IntelligenceDocument
from app.services.ask_documents import (
    DocumentExtractionError,
    RankedDocumentChunk,
    extract_document,
    rank_document_chunks,
    rank_document_chunks_hybrid,
    retrieve_document_chunks,
    serialize_document_citations,
)


def _pdf_with_pages() -> bytes:
    output = io.BytesIO()
    pdf = canvas.Canvas(output)
    pdf.drawString(72, 720, "Page one introduction")
    pdf.showPage()
    pdf.drawString(72, 720, "Basmati rice buyer contract volume 500 tonnes")
    pdf.save()
    return output.getvalue()


def test_document_extraction_failure_is_reported_without_partial_text() -> None:
    with pytest.raises(DocumentExtractionError, match="could not be extracted"):
        extract_document("broken.pdf", "application/pdf", b"not a PDF")


def test_csv_extraction_keeps_line_ranges_for_citations() -> None:
    pages = extract_document("buyers.csv", "text/csv", b"company,country\nRice House,IN\n")

    assert len(pages) == 1
    assert pages[0].location == "Lines 1-2"
    assert "Rice House" in pages[0].text


def test_document_citation_numbers_match_rendered_chunk_labels() -> None:
    document_id = uuid.uuid4()
    chunks = [
        RankedDocumentChunk(document_id, "supplier.pdf", 1, "Page 1", "First", 1.0, 0),
        RankedDocumentChunk(document_id, "supplier.pdf", 1, "Page 1", "Second", 0.9, 1),
        RankedDocumentChunk(document_id, "supplier.pdf", 2, "Page 2", "Third", 0.8, 2),
    ]
    citations = serialize_document_citations(chunks)
    assert [item["citation_numbers"] for item in citations] == [[1], [2], [3]]
    assert [item["page_number"] for item in citations] == [1, 1, 2]


def test_pdf_chunks_keep_exact_page_citation_mapping() -> None:
    pages = extract_document("contracts.pdf", "application/pdf", _pdf_with_pages())
    rows = [
        SimpleNamespace(
            document_id=uuid.uuid4(),
            page_number=page.page_number,
            location=page.location,
            content=page.text,
            document=SimpleNamespace(original_filename="contracts.pdf"),
        )
        for page in pages
    ]

    results = rank_document_chunks(rows, query="basmati buyer contract volume")

    assert results[0].page_number == 2
    assert results[0].location == "Page 2"
    assert results[0].filename == "contracts.pdf"


def test_retrieval_is_scoped_to_requested_tenant_and_documents() -> None:
    tenant_id, other_tenant_id = uuid.uuid4(), uuid.uuid4()
    allowed_id, other_document_id = uuid.uuid4(), uuid.uuid4()
    rows = [
        SimpleNamespace(
            organization_id=tenant_id,
            document_id=allowed_id,
            page_number=4,
            location="Page 4",
            content="Basmati buyer annual contract quantity",
            document=SimpleNamespace(original_filename="buyer-report.pdf"),
        ),
        SimpleNamespace(
            organization_id=other_tenant_id,
            document_id=other_document_id,
            page_number=1,
            location="Page 1",
            content="Basmati buyer annual contract quantity",
            document=SimpleNamespace(original_filename="other-tenant.pdf"),
        ),
    ]

    class Query:
        def __init__(self, values):
            self.values = values
            self.tenant_filter = None
            self.document_filter = None

        def filter(self, *clauses):
            for clause in clauses:
                if getattr(getattr(clause, "left", None), "name", None) == "organization_id":
                    self.tenant_filter = clause.right.value
                if getattr(getattr(clause, "left", None), "name", None) == "document_id":
                    self.document_filter = clause.right.value
            return self

        def all(self):
            return [
                row for row in self.values
                if row.organization_id == self.tenant_filter and row.document_id in self.document_filter
            ]

    class FakeDb:
        def query(self, model):
            if model is IntelligenceDocument.id:
                return self
            assert model is AskDocumentChunk
            return Query(rows)

        def filter(self, *clauses):
            return self

        def first(self):
            return None  # This fixture contains ordinary ASK documents.

    results = retrieve_document_chunks(
        FakeDb(),
        organization_id=tenant_id,
        document_ids=[allowed_id],
        query="Basmati buyer contract",
    )

    assert len(results) == 1
    assert results[0].document_id == allowed_id
    assert results[0].filename == "buyer-report.pdf"


def test_retrieval_ranks_relevant_chunks_ahead_of_unrelated_text() -> None:
    document_id = uuid.uuid4()
    rows = [
        SimpleNamespace(
            document_id=document_id,
            page_number=1,
            location="Page 1",
            content="Climate and rainfall patterns affect crop yields.",
            document=SimpleNamespace(original_filename="climate.pdf"),
        ),
        SimpleNamespace(
            document_id=document_id,
            page_number=7,
            location="Page 7",
            content="Basmati rice buyer annual contract volume and price terms.",
            document=SimpleNamespace(original_filename="contracts.pdf"),
        ),
    ]

    results = rank_document_chunks(rows, query="basmati rice buyer contract terms")

    assert results[0].filename == "contracts.pdf"
    assert results[0].page_number == 7


def test_hybrid_retrieval_uses_semantic_scores_to_rank_without_lexical_overlap() -> None:
    document_id = uuid.uuid4()
    rows = [
        SimpleNamespace(
            document_id=document_id,
            page_number=1,
            location="Page 1",
            content="Climate and rainfall patterns affect crop yields.",
            embedding=[0.0, 1.0],
            document=SimpleNamespace(original_filename="climate.pdf"),
        ),
        SimpleNamespace(
            document_id=document_id,
            page_number=4,
            location="Page 4",
            content="Importers source aromatic long-grain rice for retail contracts.",
            embedding=[1.0, 0.0],
            document=SimpleNamespace(original_filename="trade.pdf"),
        ),
    ]

    results = rank_document_chunks_hybrid(
        rows,
        query="buyers sourcing fragrant rice",
        query_embedding=[1.0, 0.0],
    )

    assert results[0].filename == "trade.pdf"
    assert results[0].page_number == 4
    assert len(results) == 1


def _docx_bytes() -> bytes:
    import zipfile

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Agreement Overview</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>Contract between Alpha Foods and Beta Logistics dated 2026-01-15.</w:t></w:r></w:p>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Payment Terms</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>Buyer shall remit USD 50,000 within 14 calendar days of invoice.</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def test_docx_extraction_preserves_sections_and_rejects_missing_xml() -> None:
    import zipfile

    pages = extract_document(
        "msa.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        _docx_bytes(),
    )
    assert len(pages) == 2
    assert "Agreement Overview" in pages[0].location or "Section 1" in pages[0].location
    assert "Payment Terms" in pages[1].location
    assert "USD 50,000" in pages[1].text

    bad_buf = io.BytesIO()
    with zipfile.ZipFile(bad_buf, "w") as zf:
        zf.writestr("other.xml", "<root/>")
    with pytest.raises(DocumentExtractionError, match="word/document.xml"):
        extract_document(
            "bad.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            bad_buf.getvalue(),
        )
