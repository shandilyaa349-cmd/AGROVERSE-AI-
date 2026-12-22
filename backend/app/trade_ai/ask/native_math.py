"""Deterministic trade arithmetic. Inputs are Decimal, integer, or decimal strings.

Mass units convert through kilograms. Counts retain their own dimensions. Prices
always carry a currency and a denominator unit. No exchange rates are inferred.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, localcontext
from fractions import Fraction
from functools import wraps
from typing import Callable, TypeVar

Number = Decimal | int | str
_CONTEXT = Context(prec=100, rounding=ROUND_HALF_EVEN)
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", re.ASCII)
_UNITS = {
    "g": ("mass", Decimal("0.001")),
    "kg": ("mass", Decimal("1")),
    "t": ("mass", Decimal("1000")),
    "mt": ("mass", Decimal("1000")),
    "lb": ("mass", Decimal("0.45359237")),
    "unit": ("unit", Decimal("1")),
    "bag": ("bag", Decimal("1")),
    "container": ("container", Decimal("1")),
}
_UNITS["quintal"] = ("mass", Decimal("100"))
_ALIASES = {"gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg",
            "tonne": "t", "tonnes": "t", "pound": "lb", "pounds": "lb", "lbs": "lb",
            "quintals": "quintal", "qtl": "quintal",
            "units": "unit", "bags": "bag", "containers": "container"}
_CURRENCIES = frozenset({"USD", "EUR", "GBP", "INR", "AED", "SAR", "ZAR", "AUD", "CAD", "JPY", "CNY"})
_F = TypeVar("_F", bound=Callable)


class MathInputError(ValueError):
    """An invalid, unsupported, or incompatible trade input."""


def _deterministic(fn: _F) -> _F:
    @wraps(fn)
    def wrapped(*args, **kwargs):
        with localcontext(_CONTEXT):
            try:
                return fn(*args, **kwargs)
            except DecimalException as exc:
                raise MathInputError("decimal calculation out of range") from exc

    return wrapped  # type: ignore[return-value]


def decimal_value(value: Number) -> Decimal:
    """Parse a finite bounded decimal. Floats and booleans are rejected."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
        raise MathInputError("expected a decimal string, Decimal, or integer")
    if isinstance(value, str) and (len(value) > 100 or not _NUMBER.fullmatch(value.strip())):
        raise MathInputError("invalid decimal string")
    try:
        result = Decimal(value.strip() if isinstance(value, str) else value)
    except (DecimalException, ValueError) as exc:
        raise MathInputError("invalid decimal") from exc
    if not result.is_finite() or len(result.as_tuple().digits) > 100 or not -100 <= result.adjusted() <= 100:
        raise MathInputError("decimal outside supported range")
    return result


def _nonnegative(value: Number) -> Decimal:
    result = decimal_value(value)
    if result < 0:
        raise MathInputError("value must be nonnegative")
    return result


def _unit(unit: str) -> str:
    if not isinstance(unit, str):
        raise MathInputError("unsupported unit")
    normalized = unit.strip().lower()
    normalized = _ALIASES.get(normalized, normalized)
    if normalized not in _UNITS:
        raise MathInputError("unsupported unit")
    return normalized


def _currency(currency: str) -> str:
    if not isinstance(currency, str) or currency.strip().upper() not in _CURRENCIES:
        raise MathInputError("unsupported currency")
    return currency.strip().upper()


@dataclass(frozen=True, init=False)
class Quantity:
    value: Decimal
    unit: str

    def __init__(self, value: Number, unit: str):
        object.__setattr__(self, "value", _nonnegative(value))
        object.__setattr__(self, "unit", _unit(unit))


@dataclass(frozen=True, init=False)
class Money:
    amount: Decimal
    currency: str

    def __init__(self, amount: Number, currency: str):
        object.__setattr__(self, "amount", _nonnegative(amount))
        object.__setattr__(self, "currency", _currency(currency))


@dataclass(frozen=True, init=False)
class UnitPrice:
    amount: Decimal
    currency: str
    per: str

    def __init__(self, amount: Number, currency: str, per: str):
        object.__setattr__(self, "amount", _nonnegative(amount))
        object.__setattr__(self, "currency", _currency(currency))
        object.__setattr__(self, "per", _unit(per))


@_deterministic
def convert(quantity: Quantity, unit: str) -> Quantity:
    """Convert compatible units. One metric tonne (t or mt) is 1000 kg."""
    target = _unit(unit)
    source_dim, source_factor = _UNITS[quantity.unit]
    target_dim, target_factor = _UNITS[target]
    if source_dim != target_dim:
        raise MathInputError("incompatible units")
    return Quantity(quantity.value * source_factor / target_factor, target)


@_deterministic
def cargo_weights(packages: int, net_per_package: Quantity, tare_per_package: Quantity) -> tuple[Quantity, Quantity]:
    """Return (net kg, gross kg) for identical packages, including package tare."""
    if isinstance(packages, bool) or not isinstance(packages, int) or not 0 <= packages <= 10**12:
        raise MathInputError("packages must be an integer between 0 and 10^12")
    net = convert(net_per_package, "kg").value
    tare = convert(tare_per_package, "kg").value
    return Quantity(net * packages, "kg"), Quantity((net + tare) * packages, "kg")


@_deterministic
def price_total(quantity: Quantity, price: UnitPrice) -> Money:
    """Compute an unrounded total in the price currency."""
    if _UNITS[quantity.unit][0] != _UNITS[price.per][0]:
        raise MathInputError("incompatible units")
    return Money(quantity.value * _UNITS[quantity.unit][1] * price.amount / _UNITS[price.per][1], price.currency)


@_deterministic
def percent_of(amount: Number, percent: Number) -> Decimal:
    """Apply a nonnegative percentage, including values over 100."""
    return _nonnegative(amount) * _nonnegative(percent) / Decimal(100)


@_deterministic
def percentage_change(old: Number, new: Number) -> Decimal:
    """Return signed percentage change; a zero baseline is undefined."""
    baseline = _nonnegative(old)
    if baseline == 0:
        raise MathInputError("percentage change requires a positive baseline")
    return (_nonnegative(new) - baseline) / baseline * Decimal(100)


@_deterministic
def discounted_price(price: UnitPrice, percent: Number) -> UnitPrice:
    discount = _nonnegative(percent)
    if discount > 100:
        raise MathInputError("discount must not exceed 100 percent")
    return UnitPrice(price.amount * (1 - discount / Decimal(100)), price.currency, price.per)


@dataclass(frozen=True)
class RFQ:
    product: str
    quantity: Quantity
    max_unit_price: UnitPrice | None = None


@dataclass(frozen=True)
class Offer:
    product: str
    available: Quantity
    unit_price: UnitPrice
    minimum_order: Quantity | None = None


@dataclass(frozen=True)
class MatchResult:
    matched: bool
    reasons: tuple[str, ...]
    requested_total: Money | None = None


def _product(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise MathInputError("product must be a nonempty string")
    return " ".join(name.casefold().split())


def _dimension(unit: str) -> str:
    return _UNITS[unit][0]


def _base(quantity: Quantity) -> Fraction:
    return Fraction(quantity.value) * Fraction(_UNITS[quantity.unit][1])


def _base_price(price: UnitPrice) -> Fraction:
    return Fraction(price.amount) / Fraction(_UNITS[price.per][1])


@_deterministic
def match_rfq(rfq: RFQ, offer: Offer) -> MatchResult:
    """Check exact normalized product, stock, minimum order and optional price cap.

    A total is returned when the requested quantity can be priced, even if other
    constraints fail. Currency mismatches never trigger an implicit conversion.
    """
    if rfq.quantity.value <= 0:
        raise MathInputError("RFQ quantity must be positive")
    reasons = []
    if _product(rfq.product) != _product(offer.product):
        reasons.append("product_mismatch")
    if _dimension(offer.available.unit) != _dimension(rfq.quantity.unit):
        reasons.append("stock_unit_mismatch")
    elif _base(offer.available) < _base(rfq.quantity):
        reasons.append("insufficient_stock")
    if offer.minimum_order is not None:
        if _dimension(offer.minimum_order.unit) != _dimension(rfq.quantity.unit):
            reasons.append("minimum_unit_mismatch")
        elif _base(rfq.quantity) < _base(offer.minimum_order):
            reasons.append("below_minimum_order")
    total = None
    if _dimension(offer.unit_price.per) != _dimension(rfq.quantity.unit):
        reasons.append("price_unit_mismatch")
    else:
        total = price_total(rfq.quantity, offer.unit_price)
    cap = rfq.max_unit_price
    if cap is not None:
        if cap.currency != offer.unit_price.currency:
            reasons.append("currency_mismatch")
        elif _dimension(cap.per) != _dimension(rfq.quantity.unit):
            reasons.append("cap_unit_mismatch")
        elif total is not None and _base_price(offer.unit_price) > _base_price(cap):
            reasons.append("price_above_cap")
    return MatchResult(not reasons, tuple(reasons), total)


@dataclass(frozen=True)
class RecognizedCalculation:
    operation: str
    result: Quantity | Money | Decimal


@_deterministic
def subtract_quantities(total: Quantity, allocated: Quantity) -> Quantity:
    """Subtract compatible quantities, rejecting allocations exceeding the total."""
    converted = convert(allocated, total.unit)
    remaining = total.value - converted.value
    if remaining < 0:
        raise MathInputError("allocated quantity exceeds total")
    return Quantity(remaining, total.unit)


@_deterministic
def arithmetic(left: Number, operator: str, right: Number) -> Decimal:
    a, b = decimal_value(left), decimal_value(right)
    if operator == "+":
        return a + b
    if operator == "-":
        return a - b
    if operator == "*":
        return a * b
    if operator == "/" and b:
        return a / b
    raise MathInputError("unsupported operation or division by zero")


@_deterministic
def recognize_calculation(text: str) -> RecognizedCalculation | None:
    """Recognize only complete, unambiguous commands. Unknown text returns None.

    Supported forms: 'convert 2 mt to kg', '10% of 250',
    'price 2 mt at USD 500/kg'. No expressions or code are executed.
    """
    if not isinstance(text, str) or len(text) > 200:
        return None
    n = r"([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))"
    u = r"([a-zA-Z]+)"
    text = text.strip()
    mass = r"(?:tonnes?|tons?|mt|t|kg|kilograms?|g|grams?|quintals?|qtl)"
    if m := re.fullmatch(
        rf"(?:requested\s+)?(?:cargo|quantity|stock)\s*[:=]\s*{n}\s*({mass})\s*[,. ;]+"
        rf"(?:allocated|used)\s+(?:cargo|quantity|stock)\s*[:=]\s*{n}\s*({mass})"
        rf"\s*[.!]?\s*(?:remaining\s+(?:cargo|quantity|stock)\s*\??)?",
        text, re.I,
    ):
        return RecognizedCalculation("remaining", subtract_quantities(Quantity(m[1], m[2]), Quantity(m[3], m[4])))
    if m := re.fullmatch(rf"(?:what is\s+)?{n}\s*({mass})\s+(?:minus|less)\s+{n}\s*({mass})\s*\??", text, re.I):
        return RecognizedCalculation("remaining", subtract_quantities(Quantity(m[1], m[2]), Quantity(m[3], m[4])))
    if m := re.fullmatch(
        rf"requested\s+(?:cargo|quantity|stock)\s+(?:is\s+)?{n}\s*({mass})\s+and\s+"
        rf"allocated\s+(?:cargo|quantity|stock)\s+(?:is\s+)?{n}\s*({mass})"
        rf"\s*[.!]?\s*(?:how much (?:cargo |quantity |stock )?(?:remains|is left)\s*\??)?", text, re.I,
    ):
        return RecognizedCalculation("remaining", subtract_quantities(Quantity(m[1], m[2]), Quantity(m[3], m[4])))
    if m := re.fullmatch(rf"{n}\s*([+*/-])\s*{n}\s*\??", text):
        return RecognizedCalculation("arithmetic", arithmetic(m[1], m[2], m[3]))
    if m := re.fullmatch(rf"convert\s+{n}\s+{u}\s+to\s+{u}", text, re.I):
        return RecognizedCalculation("convert", convert(Quantity(m[1], m[2]), m[3]))
    # Natural language forms must match the entire question. Never interpret
    # arbitrary expressions or infer a unit from a product description.
    unit = r"(?:metric\s+tonnes?|tonnes?|tons?|kilograms?|kg|grams?|g|quintals?|qtl|mt|t)"
    if m := re.fullmatch(
        rf"convert\s+{n}\s+({unit})(?:\s+of\s+[a-z ]{{1,50}})?\s+to\s+({unit})\s*[?.]?", text, re.I,
    ):
        source, target = (re.sub(r"^metric\s+", "", m[i], flags=re.I) for i in (2, 3))
        return RecognizedCalculation("convert", convert(Quantity(m[1], source), target))
    if m := re.fullmatch(
        rf"(?:a\s+shipment\s+has\s+)?([0-9]{{1,12}})\s+bags?\s+of\s+{n}\s*({unit})"
        rf"(?:\s+[a-z ]{{1,40}}?)?\s*[,.?]\s*what\s+is\s+the\s+total\s+weight\s+in\s+({unit})\s*\??",
        text, re.I,
    ):
        source, target = (re.sub(r"^metric\s+", "", m[i], flags=re.I) for i in (3, 4))
        total = Quantity(Quantity(m[2], source).value * int(m[1]), source)
        return RecognizedCalculation("convert", convert(total, target))
    if m := re.fullmatch(
        rf"compare\s+(?:a\s+[a-z ]{{1,40}}\s+offer\s+of\s+)?([A-Z]{{3}})\s+{n}"
        rf"\s+per\s+({unit})\s+with\s+{n}\s+per\s+({unit})"
        rf"\s+for\s+{n}\s*({unit})\s*[,.?]\s*what\s+is\s+the\s+total\s+difference\s*\??",
        text, re.I,
    ):
        def clean(value: str) -> str:
            return re.sub(r"^metric\s+", "", value, flags=re.I)
        quantity = Quantity(m[6], clean(m[7]))
        first = price_total(quantity, UnitPrice(m[2], m[1], clean(m[3])))
        second = price_total(quantity, UnitPrice(m[4], m[1], clean(m[5])))
        return RecognizedCalculation("price_difference", Money(abs(second.amount - first.amount), first.currency))
    if m := re.fullmatch(rf"{n}\s*%\s+of\s+{n}", text, re.I):
        return RecognizedCalculation("percent_of", percent_of(m[2], m[1]))
    if m := re.fullmatch(rf"price\s+{n}\s+{u}\s+at\s+{u}\s+{n}\s*/\s*{u}", text, re.I):
        return RecognizedCalculation("price_total", price_total(Quantity(m[1], m[2]), UnitPrice(m[4], m[3], m[5])))
    return None


def format_calculation(calculation: RecognizedCalculation) -> str:
    result = calculation.result
    if isinstance(result, Quantity):
        unit = "tonnes" if result.unit == "t" else result.unit
        value = format(result.value, "f")
        return f"{value} {unit}"
    if isinstance(result, Money):
        return f"{result.currency} {result.amount:f}"
    return format(result, "f")
