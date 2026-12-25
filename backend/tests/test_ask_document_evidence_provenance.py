"""Synthetic regression tests for private ASK document evidence."""

import io
import uuid
import zipfile
from types import SimpleNamespace

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.services import ask_documents as documents


def test_docx_sections_do_not_claim_physical_pages():
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>Overview</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
        '<w:r><w:t>Payment</w:t></w:r></w:p></w:body></w:document>'
    )
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", xml)
    pages = documents.extract_document("synthetic.docx", "", data.getvalue())
    assert [page.page_number for page in pages] == [None, None]
    assert pages[1].location == "Section 2: Payment"


def test_csv_locations_count_physical_lines_with_quoted_newlines():
    data = ('"first\ncontinued",value\n' + 'row,value\n' * 50).encode()
    pages = documents.extract_document("synthetic.csv", "text/csv", data)
    assert [page.location for page in pages] == ["Lines 1-51", "Lines 52-52"]


def test_citations_preserve_distinct_unindexed_passages_and_safe_labels():
    doc_id = uuid.uuid4()
    first = documents.RankedDocumentChunk(doc_id, "file\n[9].txt", None, "Section 1", "one", 1)
    second = documents.RankedDocumentChunk(doc_id, first.filename, None, "Section 1", "two", 1)
    citations = documents.serialize_document_citations([first, second, first])
    assert [c["citation_numbers"] for c in citations] == [[1, 3], [2]]
    rendered = documents.render_document_context([first, second])
    assert "\n[9]" not in rendered
    assert "\n[2]" in rendered


def test_retrieval_rejects_inconsistent_rows_and_never_calls_disallowed_provider(monkeypatch):
    org, other, doc, unattached = (uuid.uuid4() for _ in range(4))
    def row(tenant, document_id, parent_org):
        return SimpleNamespace(organization_id=tenant, document_id=document_id, page_number=1,
                               location="Page 1", content="synthetic rice",
                               document=SimpleNamespace(organization_id=parent_org, original_filename="test.txt"))

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return None

        def all(self):
            return [row(org, doc, org), row(other, doc, org), row(org, doc, other), row(org, unattached, org)]

    class Db:
        def query(self, *args):
            return Query()

    monkeypatch.setattr(documents, "private_embeddings_allowed", lambda: False)
    def forbidden(*args):
        raise AssertionError("Private query sent to a disallowed provider")

    monkeypatch.setattr(documents, "embed_texts", forbidden)
    results = documents.retrieve_document_chunks(Db(), organization_id=org, document_ids=[doc], query="rice")
    assert len(results) == 1
    assert results[0].document_id == doc


def test_retrieval_filters_unready_parent_in_sql(monkeypatch):
    # Minimal SQLite fixture exercises the actual ORM predicates without external services.
    engine = create_engine("sqlite://")
    org, ready, not_ready = (uuid.uuid4() for _ in range(3))
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE ask_documents (id CHAR(32), organization_id CHAR(32),
            uploaded_by_user_id CHAR(32), stored_file_id CHAR(32), original_filename TEXT,
            language_hint TEXT, localized_titles TEXT, content_type TEXT, size_bytes INTEGER,
            status TEXT, embedding_model TEXT, created_at DATETIME)"""))
        conn.execute(text("""CREATE TABLE ask_document_chunks (id CHAR(32), organization_id CHAR(32),
            document_id CHAR(32), chunk_index INTEGER, page_number INTEGER, location TEXT,
            content TEXT, embedding TEXT)"""))
        conn.execute(text("""CREATE TABLE intelligence_documents (id CHAR(32), organization_id CHAR(32),
            ask_document_id CHAR(32))"""))
        for identifier, status in [(ready, "ready"), (not_ready, "quarantined")]:
            conn.execute(text("""INSERT INTO ask_documents (id, organization_id, original_filename, status)
                VALUES (:id, :org, 'synthetic.txt', :status)"""),
                         {"id": identifier.hex, "org": org.hex, "status": status})
            conn.execute(text("""INSERT INTO ask_document_chunks
                (id, organization_id, document_id, chunk_index, location, content)
                VALUES (:id, :org, :doc, 0, 'Page 1', 'synthetic rice')"""),
                         {"id": uuid.uuid4().hex, "org": org.hex, "doc": identifier.hex})
    monkeypatch.setattr(documents, "private_embeddings_allowed", lambda: False)
    with Session(engine) as db:
        results = documents.retrieve_document_chunks(db, organization_id=org, document_ids=[ready, not_ready],
                                                    query="rice")
    assert [result.document_id for result in results] == [ready]
    engine.dispose()
