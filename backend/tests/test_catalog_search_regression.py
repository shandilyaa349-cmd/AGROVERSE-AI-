"""Search query construction must work with and without certificate filters."""
import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.api.v1.catalog import _build_filtered_products_query


@pytest.mark.parametrize(("term", "certification"), [
    ("chickpea", None),
    ("चना", None),
    ("Basmati", "GLOBALG.A.P."),
    ("turmeric", "organic"),
])
def test_product_search_query_compiles(term, certification):
    with Session() as db:
        query = _build_filtered_products_query(
            db, auth=None, q=term, category="pulses", origin_country=None,
            destination_country=None, hs_code=None, min_moq=None, max_moq=None,
            min_price_usd=None, max_price_usd=None, certification=certification,
            unit=None, availability=None, verification_status=None, include_demo=False,
        )
        assert str(query.statement.compile(dialect=postgresql.dialect()))
