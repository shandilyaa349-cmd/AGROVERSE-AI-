"""Bounded local extraction. The worker runs this module in a timed subprocess."""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

MAX_PAGES = 80
MAX_CHARS = 2_000_000
MAX_OCR_PAGES = 20

LABELS = {
    "invoice_number": ("invoice number", "invoice no", "invoice no."),
    "invoice_date": ("invoice date",),
    "seller": ("seller", "seller company", "supplier"),
    "buyer": ("buyer", "buyer company", "bill to"),
    "commodity": ("commodity", "product"),
    "quantity": ("quantity", "qty"),
    "unit": ("unit",),
    "unit_price": ("unit price",),
    "currency": ("currency",),
    "subtotal": ("subtotal", "sub total"),
    "tax": ("tax", "taxes"),
    "charges": ("additional charges", "charges"),
    "total": ("invoice total", "grand total", "total"),
    "payment_terms": ("payment terms",),
    "trade_terms": ("trade terms", "incoterms"),
    "shipment_reference": ("shipment reference", "shipment no"),
}
REQUIRED = ("invoice_number", "invoice_date", "seller", "buyer", "commodity", "quantity",
            "unit", "unit_price", "currency", "total")


def number(value):
    try:
        result = Decimal(str(value).replace(",", "").strip())
        return result if (result.is_finite() and 0 <= result <= Decimal("1e24")
                          and -12 <= result.as_tuple().exponent <= 24) else None
    except (InvalidOperation, ValueError):
        return None


def extract_fields(pages):
    fields, items = {}, []
    labels = {label: key for key, values in LABELS.items() for label in values}
    for page in pages:
        for line in page["text"].splitlines():
            label, sep, value = line.partition(":")
            key = labels.get(label.strip().lower())
            if sep and key and value.strip() and key not in fields:
                original = value.strip()[:500]
                fields[key] = {"original": original, "value": original, "page": page["page"]}
            if line.lower().startswith("item:"):
                cells = [v.strip() for v in line.split(":", 1)[1].split("|")]
                if len(cells) == 6 and len(items) < 200:
                    items.append(dict(zip(("commodity", "quantity", "unit", "unit_price", "currency", "total"), cells))
                                 | {"page": page["page"], "original": line[:1000]})
    for key in ("quantity", "unit_price", "subtotal", "tax", "charges", "total"):
        if key in fields:
            n = number(fields[key]["value"])
            fields[key]["value"] = str(n) if n is not None else None
    return {"fields": fields, "line_items": items}


def validate_fields(data, kind):
    fields = data.get("fields", {})
    warnings_out = []
    if kind in {"commercial_invoice", "proforma_invoice"}:
        required = [key for key in REQUIRED if not data.get("line_items") or
                    key not in {"commodity", "quantity", "unit", "unit_price"}]
        warnings_out.extend("Missing " + key.replace("_", " ") for key in required
                            if not fields.get(key, {}).get("value"))
    def val(key):
        return number(fields.get(key, {}).get("value"))
    for key in ("quantity", "unit_price", "subtotal", "tax", "charges", "total"):
        raw = fields.get(key, {}).get("value")
        if raw not in (None, "") and val(key) is None:
            warnings_out.append(f"Invalid non-negative number for {key.replace('_', ' ')}.")
    currency = fields.get("currency", {}).get("value")
    if currency and (len(currency) != 3 or not currency.isascii() or not currency.isalpha()):
        warnings_out.append("Currency must be a three-letter code.")
    invoice_date = fields.get("invoice_date", {}).get("value")
    if invoice_date:
        try:
            if date.fromisoformat(invoice_date).isoformat() != invoice_date:
                raise ValueError
        except ValueError:
            warnings_out.append("Use an ISO date (YYYY-MM-DD) for the invoice date.")
    qty, price, total = val("quantity"), val("unit_price"), val("total")
    if qty is not None and price is not None and total is not None and not data.get("line_items"):
        tax, charges = val("tax"), val("charges")
        if tax is None and "tax" in fields or charges is None and "charges" in fields:
            warnings_out.append("Tax or charges could not be validated.")
        elif abs(qty * price + (tax or 0) + (charges or 0) - total) > Decimal("0.01"):
            warnings_out.append("Quantity × unit price plus recorded tax and charges differs from total.")
    for i, item in enumerate(data.get("line_items", []), 1):
        if kind in {"commercial_invoice", "proforma_invoice"}:
            for key in ("commodity", "unit", "currency"):
                if not item.get(key):
                    warnings_out.append(f"Line {i} is missing {key}.")
        q, p, t = (number(item.get(k)) for k in ("quantity", "unit_price", "total"))
        if None in (q, p, t):
            warnings_out.append(f"Line {i} has missing or invalid numeric values.")
        currency = item.get("currency")
        if currency and (len(currency) != 3 or not currency.isascii() or not currency.isalpha() or not currency.isupper()):
            warnings_out.append(f"Line {i} currency must be a three-letter code.")
        if None not in (q, p, t) and abs(q * p - t) > Decimal("0.01"):
            warnings_out.append(f"Line {i} total differs from quantity × unit price.")
    items = data.get("line_items", [])
    if items and total is not None:
        totals = [number(item.get("total")) for item in items]
        tax, charges = val("tax"), val("charges")
        if all(t is not None for t in totals) and abs(sum(totals) + (tax or 0) + (charges or 0) - total) > Decimal("0.01"):
            warnings_out.append("Sum of line totals plus recorded tax and charges differs from total.")
    return warnings_out


def _ocr(image_bytes):
    executable = shutil.which("tesseract")
    if not executable:
        return "", "Local OCR is unavailable. Install Tesseract and retry.", []
    languages = os.environ.get("AGROVERSE_DOCUMENT_OCR_LANGUAGES", "eng")
    if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", languages):
        return "", "Local OCR language configuration is invalid.", []
    result = subprocess.run([executable, "stdin", "stdout", "-l", languages, "tsv"], input=image_bytes, capture_output=True,
                            timeout=25, check=False)
    if result.returncode:
        return "", "Local OCR failed. Check the Tesseract language installation.", []
    lines = {}
    for row in csv.DictReader(io.StringIO(result.stdout.decode("utf-8", errors="replace")), delimiter="\t"):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        key = tuple(row.get(k) for k in ("block_num", "par_num", "line_num"))
        try:
            box = {k: int(row[k]) for k in ("left", "top", "width", "height")}
        except (KeyError, ValueError, TypeError):
            continue
        lines.setdefault(key, []).append({"text": row["text"], **box})
    locations = [{"text": " ".join(w["text"] for w in words), "words": words} for words in lines.values()]
    return "\n".join(line["text"] for line in locations)[:MAX_CHARS].strip(), None, locations


def _image_png(data):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 25_000_000
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 25_000_000:
                raise ValueError("Image exceeds pixel limit.")
            im.thumbnail((2000, 2000))
            output = io.BytesIO()
            im.convert("RGB").save(output, format="PNG")
            return output.getvalue()


def extract_pages(data, suffix):
    pages, notes = [], []
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise ValueError("Encrypted PDFs and PDFs over 80 pages are unsupported.")
        ocr_count = 0
        with tempfile.TemporaryDirectory(prefix="agroverse-doc-") as tmp:
            source = Path(tmp) / "source.pdf"
            source.write_bytes(data)
            for i, page in enumerate(reader.pages, 1):
                text = (page.extract_text() or "").strip()
                method = "text"
                locations = []
                if len(text) < 12:
                    method = "ocr"
                    renderer = shutil.which("pdftoppm")
                    if not renderer or ocr_count >= MAX_OCR_PAGES:
                        notes.append(f"Page {i}: OCR renderer unavailable or page limit reached.")
                    else:
                        ocr_count += 1
                        out = Path(tmp) / f"page-{i}"
                        result = subprocess.run([renderer, "-f", str(i), "-l", str(i), "-scale-to", "1800",
                                                 "-singlefile", "-png", str(source), str(out)],
                                                capture_output=True, timeout=20, check=False)
                        image = out.with_suffix(".png")
                        if result.returncode == 0 and image.exists():
                            text, note, locations = _ocr(image.read_bytes())
                            if note:
                                notes.append(f"Page {i}: {note}")
                        else:
                            notes.append(f"Page {i}: rendering failed.")
                pages.append({"page": i, "text": text, "method": method, "locations": locations})
    elif suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        text, note, locations = _ocr(_image_png(data))
        pages.append({"page": 1, "text": text, "method": "ocr", "locations": locations})
        if note:
            notes.append(note)
    else:
        from app.services.ask_documents import extract_document
        pages = [{"page": p.page_number or i, "text": p.text, "method": "text", "location": p.location}
                 for i, p in enumerate(extract_document("document" + suffix, "", data), 1)]
    if sum(len(p["text"]) for p in pages) > MAX_CHARS:
        raise ValueError("Extracted text exceeds the limit.")
    for page in pages:
        if not page["text"].strip():
            notes.append(f"Page {page['page']}: no readable text.")
    return pages, notes


if __name__ == "__main__":
    # The parent limits execution time and input size. No document text is logged.
    try:
        data = sys.stdin.buffer.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            raise ValueError("Upload exceeds the local extraction limit.")
        pages, notes = extract_pages(data, sys.argv[1])
        if not any(p["text"].strip() for p in pages):
            print(json.dumps({"error": (notes or ["No readable text found."])[0]}))
        else:
            print(json.dumps({"pages": pages, "warnings": notes}))
    except (Exception, KeyboardInterrupt):
        print(json.dumps({"error": "Document extraction failed or exceeded a local processing limit."}))
