"""Phase 3 document OCR, trade document classification, and optional local vision hooks.

Feature flags:
- ASK_OCR_ENABLED: "true" | "false" (default "true"; gracefully reports unavailable if no engine installed)
- ASK_OCR_ENGINE: "auto" | "tesseract" | "rapidocr" | "disabled" (default "auto")
- ASK_VISION_ENABLED: "true" | "false" (default "false"; opt-in local vision model only)

Never fabricates extracted text, fields, or confidence scores.
"""

from __future__ import annotations

import base64
import io
import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

DocumentKind = Literal[
    "agricultural_certificate",
    "bill_of_lading",
    "commercial_invoice",
    "rfq_or_quotation",
    "import_export_document",
    "general_document",
]

MAX_IMAGE_PIXELS = 40_000_000
MAX_OCR_IMAGE_BYTES = 10 * 1024 * 1024
_RAPIDOCR_ENGINE: Any = None
_RAPIDOCR_LOCK: Any = None


@dataclass(frozen=True)
class OCRResult:
    text: str
    engine: str
    confidence: float | None
    status: Literal["ok", "empty", "disabled", "unavailable", "error"]
    note: str = ""


@dataclass(frozen=True)
class DocumentClassification:
    document_kind: DocumentKind
    confidence: float
    matched_markers: list[str] = field(default_factory=list)
    extracted_fields: dict[str, str] = field(default_factory=dict)


def ocr_settings() -> tuple[bool, str]:
    enabled = os.getenv("ASK_OCR_ENABLED", "true").strip().lower() in {"1", "true", "yes"}
    engine = os.getenv("ASK_OCR_ENGINE", "auto").strip().lower()
    if engine not in {"auto", "tesseract", "rapidocr", "disabled"}:
        engine = "auto"
    if not enabled or engine == "disabled":
        return False, "disabled"
    return True, engine


def available_ocr_engines() -> dict[str, bool]:
    """Detect installed OCR backends honestly without importing heavy runtimes unnecessarily."""
    has_tesseract = False
    has_rapidocr = False
    try:
        import shutil

        import pytesseract  # noqa: F401

        has_tesseract = bool(shutil.which("tesseract"))
    except ImportError:
        pass
    try:
        import rapidocr_onnxruntime  # noqa: F401

        has_rapidocr = True
    except ImportError:
        pass
    return {"tesseract": has_tesseract, "rapidocr": has_rapidocr}


def run_local_ocr(image_bytes: bytes, *, timeout_seconds: int = 10) -> OCRResult:
    """Run local Tesseract or RapidOCR on image bytes behind ASK_OCR_* flags."""
    enabled, preferred = ocr_settings()
    if not enabled:
        return OCRResult(
            text="",
            engine="disabled",
            confidence=None,
            status="disabled",
            note="Local OCR is disabled via ASK_OCR_ENABLED/ASK_OCR_ENGINE.",
        )

    avail = available_ocr_engines()
    chosen: str | None = None
    if preferred == "tesseract":
        chosen = "tesseract" if avail["tesseract"] else None
    elif preferred == "rapidocr":
        chosen = "rapidocr" if avail["rapidocr"] else None
    else:  # auto
        if avail["tesseract"]:
            chosen = "tesseract"
        elif avail["rapidocr"]:
            chosen = "rapidocr"

    if not chosen:
        return OCRResult(
            text="",
            engine="none",
            confidence=None,
            status="unavailable",
            note=(
                "No local OCR engine installed. Install Tesseract + pytesseract or "
                "rapidocr-onnxruntime to extract text from scanned PDFs and images."
            ),
        )

    if len(image_bytes) > MAX_OCR_IMAGE_BYTES:
        return OCRResult(
            text="",
            engine=chosen,
            confidence=None,
            status="error",
            note="Image exceeds safe byte-size limit for OCR.",
        )
    try:
        import warnings

        from PIL import Image

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
            with Image.open(io.BytesIO(image_bytes)) as img:
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    return OCRResult(
                        text="",
                        engine=chosen,
                        confidence=None,
                        status="error",
                        note="Image exceeds safe pixel limit for OCR.",
                    )
                if chosen == "tesseract":
                    import pytesseract

                    text = (pytesseract.image_to_string(img, timeout=timeout_seconds) or "").strip()
                    conf: float | None = None
                    if text:
                        try:
                            data = pytesseract.image_to_data(
                                img, output_type=pytesseract.Output.DICT, timeout=timeout_seconds
                            )
                            scores = [
                                float(c) for c in (data.get("conf") or [])
                                if str(c).strip() not in {"", "-1"} and float(c) >= 0
                            ]
                            if scores:
                                conf = round(sum(scores) / (len(scores) * 100.0), 2)
                        except Exception:
                            conf = None
                    return OCRResult(
                        text=text,
                        engine="tesseract",
                        confidence=conf,
                        status="ok" if text else "empty",
                        note="Extracted via local Tesseract OCR; review numbers and stamps manually.",
                    )
                import threading

                global _RAPIDOCR_ENGINE, _RAPIDOCR_LOCK
                if _RAPIDOCR_LOCK is None:
                    _RAPIDOCR_LOCK = threading.Lock()
                with _RAPIDOCR_LOCK:
                    if _RAPIDOCR_ENGINE is None:
                        from rapidocr_onnxruntime import RapidOCR

                        _RAPIDOCR_ENGINE = RapidOCR()
                    engine = _RAPIDOCR_ENGINE
                with io.BytesIO() as rgb_bytes:
                    img.convert("RGB").save(rgb_bytes, format="PNG")
                    raw, _ = engine(rgb_bytes.getvalue())
            lines: list[str] = []
            confs: list[float] = []
            for item in raw or []:
                if isinstance(item, (list, tuple)) and len(item) >= 3 and item[1]:
                    lines.append(str(item[1]).strip())
                    try:
                        confs.append(float(item[2]))
                    except (TypeError, ValueError):
                        pass
            joined = "\n".join(lines).strip()
            avg_conf = round(sum(confs) / len(confs), 2) if confs else None
            return OCRResult(
                text=joined,
                engine="rapidocr",
                confidence=avg_conf,
                status="ok" if joined else "empty",
                note="Extracted via local RapidOCR; review numbers and stamps manually.",
            )
    except Exception as exc:
        return OCRResult(
            text="",
            engine=chosen,
            confidence=None,
            status="error",
            note=f"Local OCR failed ({type(exc).__name__}).",
        )


def describe_image_with_local_vision(
    image_bytes: bytes,
    prompt: str = "Extract visible text, tables, dates, HS codes, and key trade document fields verbatim. Do not guess illegible text.",
    *,
    timeout_seconds: float = 45.0,
) -> dict[str, Any] | None:
    """Optional opt-in local vision inference via Ollama when ASK_VISION_ENABLED=true."""
    if os.getenv("ASK_VISION_ENABLED", "false").strip().lower() not in {"1", "true", "yes"}:
        return None
    if len(image_bytes) > MAX_OCR_IMAGE_BYTES:
        return None
    try:
        import warnings

        from PIL import Image

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
            with Image.open(io.BytesIO(image_bytes)) as img:
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    return None
    except Exception:
        return None
    from app.core.config import get_settings
    from app.services.ai_providers import validate_local_url
    from app.trade_ai.ask.model_router import select_best_local_model

    decision = select_best_local_model(task_complexity="vision")
    if not decision.model:
        return None
    settings = get_settings()
    try:
        url = validate_local_url(settings.OLLAMA_BASE_URL)
        encoded = base64.b64encode(image_bytes).decode("ascii")
        resp = httpx.post(
            f"{url}/api/chat",
            json={
                "model": decision.model,
                "stream": False,
                "messages": [{"role": "user", "content": prompt, "images": [encoded]}],
                "options": {"temperature": 0.0, "num_predict": 700},
            },
            timeout=timeout_seconds,
            trust_env=False,
        )
        resp.raise_for_status()
        data = resp.json()
        text = ((data.get("message") or {}).get("content") or "").strip() if isinstance(data, dict) else ""
        if not text:
            return None
        return {"text": text, "model": decision.model, "provider": "ollama_vision"}
    except Exception:
        return None


_DOC_PATTERNS: tuple[tuple[DocumentKind, tuple[str, ...]], ...] = (
    (
        "agricultural_certificate",
        (
            "phytosanitary", "apeda", "fssai", "e-rcmc", "rcmc", "certificate of origin",
            "organic certificate", "fumigation", "health certificate", "quality certificate",
            "analysis certificate", "coa", "npop", "spices board",
        ),
    ),
    (
        "bill_of_lading",
        (
            "bill of lading", "b/l no", "bl no", "shipper", "consignee",
            "port of loading", "port of discharge", "vessel", "voyage", "container no",
            "notify party", "on board",
        ),
    ),
    (
        "commercial_invoice",
        (
            "commercial invoice", "invoice no", "invoice date", "proforma invoice",
            "unit price", "total amount", "incoterms", "fob", "cif", "subtotal", "tax invoice",
        ),
    ),
    (
        "rfq_or_quotation",
        (
            "request for quotation", "rfq", "quotation", "quote no", "validity",
            "moq", "minimum order", "lead time", "payment terms", "delivery terms",
        ),
    ),
    (
        "import_export_document",
        (
            "shipping bill", "packing list", "customs declaration", "iec", "dgft",
            "letter of credit", "bill of entry", "hs code", "hsn", "export declaration",
        ),
    ),
)

_FIELD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hs_code", re.compile(r"\b(?:hs(?:\s*code)?|hsn)\s*[:#-]?\s*(\d{4,10})\b", re.I)),
    ("invoice_no", re.compile(r"\binvoice\s*(?:no\.?|number|#)\s*[:#-]?\s*((?=[A-Z0-9/\-]*\d)[A-Z0-9/\-]{3,40})\b", re.I)),
    ("bl_no", re.compile(r"\b(?:b/l|bill\s+of\s+lading)\s*(?:no\.?|number|#)\s*[:#-]?\s*((?=[A-Z0-9/\-]*\d)[A-Z0-9/\-]{4,40})\b", re.I)),
    ("iec_no", re.compile(r"\b(?i:iec\s*(?:no\.?|number|code)?)\s*[:#-]?\s*([A-Z]{5}\d{4}[A-Z]|\d{10})\b")),
    ("certificate_no", re.compile(r"\bcertificate\s*(?:no\.?|number|#)\s*[:#-]?\s*((?=[A-Z0-9/\-]*\d)[A-Z0-9/\-]{3,40})\b", re.I)),
    ("incoterm", re.compile(r"\b(EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP)\b")),
)


def classify_trade_document(filename: str, text: str) -> DocumentClassification:
    """Classify an agricultural trade document and extract only verbatim matched identifiers."""
    blob = f"{filename} {text or ''}".lower()
    best_kind: DocumentKind = "general_document"
    best_markers: list[str] = []
    for kind, markers in _DOC_PATTERNS:
        hits = [m for m in markers if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", blob)]
        if len(hits) > len(best_markers):
            best_kind = kind
            best_markers = hits

    confidence = round(min(0.95, 0.25 + 0.15 * len(best_markers)), 2) if best_markers else 0.2
    fields: dict[str, str] = {}
    for field_name, pattern in _FIELD_PATTERNS:
        match = pattern.search(text or "")
        if match:
            fields[field_name] = match.group(1).strip()

    return DocumentClassification(
        document_kind=best_kind,
        confidence=confidence,
        matched_markers=best_markers[:8],
        extracted_fields=fields,
    )
