from types import SimpleNamespace
from uuid import uuid4

from app.services.ask_documents import _document_tokens, rank_document_chunks


def test_hindi_combining_marks_survive_keyword_retrieval():
    rows = [SimpleNamespace(document_id=uuid4(), document=SimpleNamespace(original_filename=name),
                            content=content, page_number=1, location="Page 1", chunk_index=0)
            for name, content in (("rice.txt", "चावल की कीमत 420 रुपये है"),
                                  ("onion.txt", "प्याज की कीमत 200 रुपये है"))]
    assert "चावल" in _document_tokens("चावल की कीमत क्या है")
    results = rank_document_chunks(rows, query="चावल की कीमत क्या है")
    assert [row.filename for row in results][0] == "rice.txt"


def test_mixed_script_query_preserves_english_and_hindi_words():
    assert _document_tokens("Rice, चावल और turmeric") == ["rice", "चावल", "और", "turmeric"]
