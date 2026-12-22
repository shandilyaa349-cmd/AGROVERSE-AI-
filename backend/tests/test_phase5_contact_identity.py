"""Public contacts must be tied to the named company and its source site."""

from app.trade_ai.ask.orchestrator import supported_business_contact
from app.trade_ai.ask.schemas import ContactObservation, FieldEvidence


def fixture():
    contact = ContactObservation(contact_type="email", normalized_value="sales@rice.example",
                                 source_url="https://rice.example/contact")
    identity = FieldEvidence(field_name="legal_name", field_value="Rice Trading", excerpt="Rice Trading",
                             source_url="https://rice.example/about", source_type="public_web", provider_name="fixture")
    proof = FieldEvidence(field_name="business_email", field_value=contact.normalized_value,
                          excerpt="Sales: sales@rice.example", source_url=contact.source_url,
                          source_type="public_web", provider_name="fixture")
    return contact, identity, proof


def test_contact_requires_matching_company_and_public_site():
    contact, identity, proof = fixture()
    assert supported_business_contact(contact, [identity, proof], "Rice Trading")
    assert not supported_business_contact(contact, [identity, proof], "Other Trading")
    assert not supported_business_contact(contact, [identity, proof])
    identity.source_url = "https://other.example/about"
    assert not supported_business_contact(contact, [identity, proof], "Rice Trading")


def test_contact_rejects_conflicting_or_unpublished_evidence():
    contact, identity, proof = fixture()
    proof.is_conflicting = True
    assert not supported_business_contact(contact, [identity, proof], "Rice Trading")
    proof.is_conflicting = False
    proof.excerpt = "Contact us for details"
    assert not supported_business_contact(contact, [identity, proof], "Rice Trading")
    contact.syntax_valid = False
    assert not supported_business_contact(contact, [identity, proof], "Rice Trading")
