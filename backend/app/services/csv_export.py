"""Formula-injection-safe CSV shortlist exporter."""

from __future__ import annotations

from typing import Iterable, Sequence

try:
    from app.security.sanitization import render_safe_csv
except ImportError:  # pragma: no cover
    import csv
    import io

    def _escape(val: object) -> str:
        s = "" if val is None else str(val)
        if s.lstrip(" ").startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + s
        return s

    def render_safe_csv(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\r\n")
        writer.writerow([_escape(h) for h in headers])
        for row in rows:
            writer.writerow([_escape(c) for c in row])
        return buf.getvalue()


PRODUCT_CSV_HEADERS = [
    "product_id",
    "title",
    "category",
    "hs_code",
    "variety_grade",
    "origin_country",
    "origin_state",
    "destination_markets",
    "moq",
    "unit",
    "price_min_usd",
    "price_max_usd",
    "availability_status",
    "supplier_name",
    "verification_status",
    "is_demo",
]


def export_products_csv(rows: Iterable[Sequence[object]]) -> str:
    return render_safe_csv(PRODUCT_CSV_HEADERS, rows)
