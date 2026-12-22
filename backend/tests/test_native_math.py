"""Synthetic, offline tests for native trade arithmetic."""

from decimal import ROUND_DOWN, Decimal, localcontext

import pytest

from app.trade_ai.ask.native_math import (
    RFQ,
    MathInputError,
    Money,
    Offer,
    Quantity,
    UnitPrice,
    cargo_weights,
    convert,
    decimal_value,
    discounted_price,
    match_rfq,
    percent_of,
    percentage_change,
    price_total,
    recognize_calculation,
)


@pytest.mark.parametrize(("value", "unit", "target", "expected"), [
    ("1.25", "MT", "kg", "1250"),
    ("2500", "grams", "kg", "2.5"),
    ("1", "lb", "kg", "0.45359237"),
    ("1000", "kg", "tonnes", "1"),
    ("4", "bags", "bag", "4"),
])
def test_convert(value, unit, target, expected):
    assert convert(Quantity(value, unit), target).value == Decimal(expected)


def test_cargo_weights_and_prices():
    net, gross = cargo_weights(200, Quantity("50", "kg"), Quantity("250", "g"))
    assert net == Quantity("10000", "kg")
    assert gross == Quantity("10050", "kg")
    assert price_total(net, UnitPrice("425.50", "usd", "mt")) == Money("4255", "USD")
    assert price_total(Quantity("12", "bag"), UnitPrice("2.25", "EUR", "bag")) == Money("27", "EUR")


def test_percentages():
    assert percent_of("250.50", "12") == Decimal("30.06")
    assert percent_of("10", "150") == Decimal("15")
    assert percentage_change("80", "100") == Decimal("25")
    assert percentage_change("100", "80") == Decimal("-20")
    assert discounted_price(UnitPrice("99.90", "USD", "kg"), "10") == UnitPrice("89.91", "USD", "kg")
    assert discounted_price(UnitPrice("5", "USD", "kg"), 100).amount == 0


@pytest.mark.parametrize("value", [True, 1.2, "NaN", Decimal("NaN"), Decimal("Infinity"), "1e3", "1,000", "", None])
def test_invalid_decimal(value):
    with pytest.raises(MathInputError):
        decimal_value(value)


@pytest.mark.parametrize("call", [
    lambda: Quantity("-1", "kg"),
    lambda: Quantity("1", "unknown"),
    lambda: UnitPrice("1", "XXX", "kg"),
    lambda: convert(Quantity(1, "bag"), "kg"),
    lambda: cargo_weights(-1, Quantity(1, "kg"), Quantity(1, "kg")),
    lambda: cargo_weights(True, Quantity(1, "kg"), Quantity(1, "kg")),
    lambda: cargo_weights(1, Quantity(1, "bag"), Quantity(1, "kg")),
    lambda: percentage_change(0, 10),
    lambda: percent_of(1, -1),
    lambda: discounted_price(UnitPrice(1, "USD", "kg"), 101),
])
def test_invalid_operations(call):
    with pytest.raises(MathInputError):
        call()


def test_rfq_matching_converts_units_and_compares_price_denominators():
    rfq = RFQ("  Green  Rice ", Quantity("2", "mt"), UnitPrice("0.50", "USD", "kg"))
    offer = Offer("green rice", Quantity("2500", "kg"), UnitPrice("500", "USD", "t"), Quantity("500", "kg"))
    result = match_rfq(rfq, offer)
    assert result.matched and result.reasons == ()
    assert result.requested_total == Money("1000", "USD")


def test_rfq_reports_all_failed_constraints():
    rfq = RFQ("rice", Quantity("2", "t"), UnitPrice("400", "USD", "t"))
    offer = Offer("wheat", Quantity("1", "t"), UnitPrice("450", "USD", "t"), Quantity("3", "t"))
    result = match_rfq(rfq, offer)
    assert not result.matched
    assert result.reasons == ("product_mismatch", "insufficient_stock", "below_minimum_order", "price_above_cap")
    assert result.requested_total == Money("900", "USD")


def test_rfq_never_infers_units_or_currency():
    rfq = RFQ("rice", Quantity(2, "t"), UnitPrice(5, "USD", "t"))
    offer = Offer("rice", Quantity(10, "bag"), UnitPrice(2, "EUR", "bag"), Quantity(1, "container"))
    result = match_rfq(rfq, offer)
    assert result.reasons == ("stock_unit_mismatch", "minimum_unit_mismatch", "price_unit_mismatch", "currency_mismatch")
    assert result.requested_total is None
    with pytest.raises(MathInputError):
        match_rfq(RFQ("rice", Quantity(0, "kg")), offer)


def test_cap_unit_mismatch_and_optional_cap():
    offer = Offer("rice", Quantity(10, "kg"), UnitPrice(5, "USD", "kg"))
    assert match_rfq(RFQ("rice", Quantity(1, "kg")), offer).matched
    result = match_rfq(RFQ("rice", Quantity(1, "kg"), UnitPrice(5, "USD", "bag")), offer)
    assert result.reasons == ("cap_unit_mismatch",)


def test_global_decimal_context_does_not_affect_results():
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = ROUND_DOWN
        assert price_total(Quantity("1234.56", "kg"), UnitPrice("2.34", "USD", "kg")).amount == Decimal("2888.8704")
        assert convert(Quantity(1, "kg"), "lb").value > Decimal("2.20462")


def test_recognizer_accepts_only_complete_commands():
    assert recognize_calculation("convert 2 mt to kg").result == Quantity(2000, "kg")
    assert recognize_calculation("10% of 250").result == Decimal(25)
    assert recognize_calculation("price 2 mt at USD 500/kg").result == Money(1000000, "USD")
    assert recognize_calculation("2 + 2").result == Decimal(4)
    for text in ("__import__('os')", "10% of 250; print(1)", "convert 2 kg to t extra", "x" * 201):
        assert recognize_calculation(text) is None
    with pytest.raises(MathInputError):
        recognize_calculation("convert -2 kg to t")


@pytest.mark.parametrize(("question", "expected"), [
    ("Convert 2500 kilograms of rice to metric tonnes.", Quantity("2.5", "t")),
    ("A shipment has 40 bags of 50 kg rice each. What is the total weight in tonnes?", Quantity(2, "t")),
    ("Compare a rice offer of USD 500 per tonne with 600 per tonne for 20 tonnes. "
     "What is the total difference?", Money(2000, "USD")),
])
def test_natural_language_calculations(question, expected):
    assert recognize_calculation(question).result == expected


def test_natural_language_calculations_do_not_guess():
    assert recognize_calculation("Compare USD 500 per tonne with EUR 600 per tonne for 20 tonnes.") is None
    assert recognize_calculation("Convert 2500 kg to tonnes and run a script") is None
    with pytest.raises(MathInputError):
        recognize_calculation("Convert -2500 kg of rice to tonnes.")
