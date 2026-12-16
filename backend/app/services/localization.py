"""Reviewed interface locale identifiers and canonical agricultural search aliases."""
import json
import os
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

LOCALES = ("en", "hi", "ar", "fr", "es", "pt")
CURRENCIES = ("INR", "USD", "AED", "EUR", "GBP")

# Search synonyms identify commodities, never grades or HS classifications.
COMMODITY_ALIASES = {
    "rice": ("rice", "चावल", "बासमती", "बासमती चावल", "أرز", "الأرز", "أرز بسمتي", "بسمتي", "riz", "arroz"),
    "wheat": ("wheat", "गेहूं", "गेहूँ", "قمح", "القمح", "blé", "trigo"),
    "turmeric": ("turmeric", "हल्दी", "كركم", "curcuma", "cúrcuma"),
    "ginger": ("ginger", "अदरक", "زنجبيل", "gingembre", "jengibre", "gengibre"),
    "cumin": ("cumin", "जीरा", "كمون", "comino", "cominho"),
    "maize": ("maize", "corn", "मक्का", "ذرة", "maïs", "maíz", "milho"),
    "chickpea": ("chickpea", "चना", "حمص", "pois chiche", "garbanzo", "grão-de-bico"),
    "mango": ("mango", "आम", "مانجو", "mangue"),
    "sesame": ("sesame", "तिल", "سمسم", "sésame", "sésamo", "gergelim"),
    "lentil": ("lentil", "मसूर", "عدس", "lentille", "lenteja", "lentilha"),
    "cashew": ("cashew", "काजू", "كاجو", "noix de cajou", "anacardo", "castanha de caju"),
    "onion": ("onion", "प्याज", "بصل", "oignon", "cebolla", "cebola"),
    "garlic": ("garlic", "लहसुन", "ثوم", "ail", "ajo", "alho"),
}


def normalized(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold().strip()


def commodity_terms(query: str) -> list[str]:
    text = normalized(query)
    found = []
    for canonical, aliases in COMMODITY_ALIASES.items():
        forms = (*aliases, *("ال" + alias for alias in aliases if re.match(r"^[\u0600-\u06ff]+$", alias)
                             and not alias.startswith("ال")))
        if any(re.search(r"(?<!\w)" + re.escape(normalized(alias)) + r"(?!\w)", text) for alias in forms):
            found.append(canonical)
    return found


VALIDATION_MESSAGES = {
    "hi": {"missing": "यह फ़ील्ड आवश्यक है।", "greater_than": "मान निर्धारित सीमा से अधिक होना चाहिए।",
           "string_too_short": "दर्ज किया गया पाठ बहुत छोटा है।"},
    "ar": {"missing": "هذا الحقل مطلوب.", "greater_than": "يجب أن تكون القيمة أكبر من الحد المحدد.",
           "string_too_short": "النص المدخل قصير جداً."},
    "fr": {"missing": "Ce champ est obligatoire.", "greater_than": "La valeur doit dépasser la limite.",
           "string_too_short": "Le texte est trop court."},
    "es": {"missing": "Este campo es obligatorio.", "greater_than": "El valor debe superar el límite.",
           "string_too_short": "El texto es demasiado corto."},
    "pt": {"missing": "Este campo é obrigatório.", "greater_than": "O valor deve exceder o limite.",
           "string_too_short": "O texto é muito curto."},
}


def validation_message(language: str, error_type: str, original: str) -> str:
    base = language.lower().split(",")[0].split(";")[0].split("-")[0]
    return VALIDATION_MESSAGES.get(base, {}).get(error_type, original)


# Match the complete original template before translating. User-authored text stays untouched.
NOTIFICATION_BODIES = {
    "Your RFQ is open for review.": (
        "आपका कोटेशन अनुरोध समीक्षा के लिए खुला है।", "طلب عرض السعر مفتوح للمراجعة.",
        "Votre demande de devis est ouverte à la révision.", "Su solicitud está abierta para revisión.",
        "Sua solicitação está aberta para revisão."),
    "You received a new trade message on AGROVERSE AI.": (
        "आपको AGROVERSE AI पर नया व्यापार संदेश मिला है।", "تلقيت رسالة تجارية جديدة على AGROVERSE AI.",
        "Vous avez reçu un nouveau message commercial sur AGROVERSE AI.", "Recibió un nuevo mensaje comercial en AGROVERSE AI.",
        "Você recebeu uma nova mensagem comercial no AGROVERSE AI."),
    "A counterparty posted a reply.": (
        "दूसरे पक्ष ने उत्तर दिया है।", "أرسل الطرف الآخر ردًا.", "L’autre partie a répondu.",
        "La otra parte respondió.", "A outra parte respondeu."),
    "Buyer accepted your quotation. Proceed to agreed order record.": (
        "खरीदार ने आपका कोटेशन स्वीकार कर लिया है। सहमत ऑर्डर रिकॉर्ड देखें।",
        "قبل المشتري عرضك. انتقل إلى سجل الطلب المتفق عليه.",
        "L’acheteur a accepté votre devis. Consultez la commande convenue.",
        "El comprador aceptó su cotización. Consulte el pedido acordado.",
        "O comprador aceitou sua cotação. Consulte o pedido acordado."),
}
NOTIFICATION_PREFIXES = {
    "RFQ published: ": ("अनुरोध प्रकाशित: ", "نُشر طلب عرض السعر: ", "Demande publiée : ", "Solicitud publicada: ", "Solicitação publicada: "),
    "New quote received on ": ("नया कोटेशन मिला: ", "وصل عرض سعر جديد بشأن ", "Nouveau devis reçu pour ", "Nueva cotización para ", "Nova cotação para "),
    "Quote accepted for ": ("कोटेशन स्वीकार हुआ: ", "قُبل العرض الخاص بـ ", "Devis accepté pour ", "Cotización aceptada para ", "Cotação aceita para "),
    "New trade inquiry: ": ("नई व्यापार पूछताछ: ", "استفسار تجاري جديد: ", "Nouvelle demande commerciale : ", "Nueva consulta comercial: ", "Nova consulta comercial: "),
}


def localize_notification(title: str, body: str, locale: str) -> tuple[str, str, bool]:
    if locale not in LOCALES[1:]:
        return title, body, False
    index = LOCALES.index(locale) - 1
    translated_title = title
    for prefix, translations in NOTIFICATION_PREFIXES.items():
        if title.startswith(prefix):
            translated_title = translations[index] + title[len(prefix):]
            break
    translated_body = NOTIFICATION_BODIES.get(body, (body,) * 5)[index]
    return translated_title, translated_body, translated_title != title or translated_body != body


def configured_rate(base: str, quote: str, now: datetime | None = None) -> dict | None:
    """Return only a fresh, operator-verified rate from an approved official source."""
    now = now or datetime.now(UTC)
    try:
        rows = json.loads(os.getenv("AGROVERSE_FX_RATES_JSON", "[]"))
        if not isinstance(rows, list) or len(rows) > 100:
            return None
        for row in rows:
            if not isinstance(row, dict) or row.get("base") != base or row.get("quote") != quote:
                continue
            url = urlparse(str(row.get("source_url", "")))
            host = (url.hostname or "").lower()
            if url.scheme != "https" or url.username or url.password or not any(
                host == domain or host.endswith("." + domain) for domain in ("ecb.europa.eu", "rbi.org.in")
            ):
                continue
            stamp = datetime.fromisoformat(str(row.get("observed_at", "")).replace("Z", "+00:00"))
            rate = Decimal(str(row.get("rate", "")))
            if stamp.tzinfo is None or not now - timedelta(days=7) <= stamp <= now or not rate.is_finite() or not 0 < rate <= Decimal("1000000000"):
                continue
            return {"rate": rate, "source_url": url.geturl(), "observed_at": stamp.astimezone(UTC).isoformat()}
    except (ValueError, TypeError, InvalidOperation):
        return None
    return None
