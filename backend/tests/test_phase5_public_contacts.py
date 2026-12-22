import importlib
from pathlib import Path

import pytest


@pytest.fixture
def contact_probe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("phase5_public_contacts")


def test_contact_phone_rejects_truncated_and_mismatched_numbers(contact_probe):
    plausible_phone = contact_probe.plausible_phone
    assert plausible_phone("+971561780401", "AE")
    assert plausible_phone("+919876543210", "IN")
    assert not plausible_phone("+9199949990", "IN")
    assert not plausible_phone("+971561780401", "IN")
    assert not plausible_phone("+971561780401", None)


def test_host_normalizes_only_www_and_rejects_invalid_urls(contact_probe):
    host = contact_probe.host
    assert host("https://www.example.com/contact") == "example.com"
    assert host("https://other.example.com/contact") != "example.com"
    assert host("https://[invalid") == ""
