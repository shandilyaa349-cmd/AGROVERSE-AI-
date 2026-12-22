"""Opt-in SQL contract test with a real local model and disposable pgvector DB.

Requires PHASE4_DISPOSABLE_PGVECTOR_URL on loopback port 15432 and a native
embedding manifest. Uses temporary tables and rolls back. Never runs by default.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.mark.integration
def test_local_model_pgvector_reindex_and_fingerprint_filter():
    raw = os.getenv("PHASE4_DISPOSABLE_PGVECTOR_URL")
    if not raw:
        pytest.skip("Disposable pgvector URL not provided")
    url = make_url(raw)
    if (url.drivername != "postgresql+pg8000" or url.host not in {"127.0.0.1", "::1"}
            or url.port != 15432 or url.database != "phase4_embeddings_test" or url.query):
        pytest.fail("Expected the dedicated loopback pgvector test database")
    if not os.getenv("AGROVERSE_NATIVE_EMBEDDING_MANIFEST"):
        pytest.fail("A local native embedding manifest is required")

    from app.trade_ai.ask.native_embeddings import configured_embeddings

    model = configured_embeddings()
    vectors = model.embed_texts(["Synthetic rice shipment", "Synthetic wheat shipment", "rice shipment"])
    def encode(vector):
        return "[" + ",".join(map(str, vector)) + "]"

    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(text("CREATE TEMP TABLE phase4_chunks "
                                        "(id integer PRIMARY KEY, fingerprint text, embedding vector(768)) "
                                        "ON COMMIT DROP"))
                insert = text("INSERT INTO phase4_chunks VALUES (:id, :fp, CAST(:v AS vector(768)))")
                connection.execute(insert, {"id": 1, "fp": "legacy", "v": encode(vectors[1])})
                connection.execute(insert, {"id": 2, "fp": model.fingerprint, "v": encode(vectors[1])})
                query = text("SELECT id FROM phase4_chunks WHERE fingerprint = :fp "
                             "ORDER BY embedding <=> CAST(:q AS vector(768)), id")
                params = {"fp": model.fingerprint, "q": encode(vectors[2])}
                assert connection.execute(query, params).scalars().all() == [2]
                connection.execute(text("UPDATE phase4_chunks SET fingerprint = :fp, "
                                        "embedding = CAST(:v AS vector(768)) WHERE id = 1"),
                                   {"fp": model.fingerprint, "v": encode(vectors[0])})
                assert connection.execute(query, params).scalars().all() == [1, 2]
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
