from __future__ import annotations

import base64

import pytest

from app.services.email import GmailDraftAdapter
from app.services.outreach_email import (
    InMemoryApprovalRecordStore,
    InMemorySuppressionChecker,
    OutreachEmailService,
    OutreachSuppressedError,
    render_outreach_email,
)
from app.services.outreach_replies import ReplyNormalizationError, normalize_inbound_reply


def _draft(service: OutreachEmailService):
    draft = render_outreach_email(
        draft_id="draft-1",
        organization_id="org-1",
        created_by_user_id="user-1",
        recipient_email=" Buyer@Example.com ",
        recipient_name="Buyer Team",
        recipient_company="Example Imports",
        subject="Basmati rice availability",
        text_body="Hello Buyer Team,\n\nPlease share current availability.",
        metadata={"rfq_id": "rfq-1"},
    )
    service.create_draft(draft)
    return draft


def test_render_outreach_email_normalizes_address_and_escapes_fallback_html() -> None:
    draft = render_outreach_email(
        organization_id="org-1",
        created_by_user_id="user-1",
        recipient_email="Buyer@Example.com",
        recipient_name="Buyer",
        recipient_company="Imports",
        subject="  Subject   with spacing ",
        text_body="Hello <buyer>\n\nLine two.",
    )

    assert draft.recipient_email == "buyer@example.com"
    assert draft.subject == "Subject with spacing"
    assert "&lt;buyer&gt;" in draft.html_body
    assert draft.metadata == {}


def test_dry_run_requires_human_approval_and_never_uses_live_transport() -> None:
    checker = InMemorySuppressionChecker()
    service = OutreachEmailService(
        approval_store=InMemoryApprovalRecordStore(),
        suppression_checker=checker,
    )
    draft = _draft(service)

    blocked = service.dry_run_send(draft_id=draft.draft_id, organization_id="org-1")
    assert blocked.status == "blocked"
    assert blocked.reason == "explicit_human_approval_required"
    assert service.dry_run_adapter.calls == []

    approval = service.approve_draft(
        draft_id=draft.draft_id,
        organization_id="org-1",
        actor_user_id="reviewer-1",
        note="Reviewed recipient and content",
    )
    result = service.dry_run_send(draft_id=draft.draft_id, organization_id="org-1")

    assert approval.decision == "approved"
    assert result.status == "dry_run"
    assert result.would_send is True
    assert result.approval_id == approval.approval_id
    assert result.dispatch is not None
    assert result.dispatch.provider == "dry_run"
    assert service.dry_run_adapter.calls[0]["dedupe_key"] == "outreach-draft/draft-1"


def test_suppression_is_checked_when_draft_is_created_and_again_before_dry_run() -> None:
    checker = InMemorySuppressionChecker({"blocked@example.com"})
    service = OutreachEmailService(suppression_checker=checker)
    blocked_draft = render_outreach_email(
        organization_id="org-1",
        created_by_user_id="user-1",
        recipient_email="blocked@example.com",
        recipient_name="Blocked",
        recipient_company="Blocked Co",
        subject="Test",
        text_body="Test body",
    )
    with pytest.raises(OutreachSuppressedError):
        service.create_draft(blocked_draft)

    draft = _draft(service)
    service.approve_draft(
        draft_id=draft.draft_id,
        organization_id="org-1",
        actor_user_id="reviewer-1",
    )
    checker.add(draft.recipient_email)
    result = service.dry_run_send(draft_id=draft.draft_id, organization_id="org-1")
    assert result.status == "blocked"
    assert result.reason == "suppressed_or_do_not_contact"
    assert service.dry_run_adapter.calls == []


def test_organization_isolation_and_rejection_are_enforced() -> None:
    service = OutreachEmailService()
    draft = _draft(service)

    with pytest.raises(KeyError):
        service.dry_run_send(draft_id=draft.draft_id, organization_id="other-org")

    rejection = service.reject_draft(
        draft_id=draft.draft_id,
        organization_id="org-1",
        actor_user_id="reviewer-1",
        note="Needs a verified contact",
    )
    result = service.dry_run_send(draft_id=draft.draft_id, organization_id="org-1")
    assert rejection.decision == "rejected"
    assert result.status == "blocked"
    assert result.reason == "explicit_human_approval_required"


def test_resend_metadata_without_fetched_body_does_not_fabricate_reply_content() -> None:
    reply = normalize_inbound_reply(
        {
            "type": "email.received",
            "data": {
                "email_id": "re_123",
                "from": "Buyer <Buyer@Example.com>",
                "to": ["desk@agroverse.example"],
                "subject": "Re: Rice inquiry",
            },
        },
        provider="resend",
    )

    assert reply.provider_message_id == "re_123"
    assert reply.sender_email == "buyer@example.com"
    assert reply.recipient_emails == ("desk@agroverse.example",)
    assert reply.body_text == ""


def test_gmail_reply_decodes_body_and_removes_quoted_history() -> None:
    body = base64.urlsafe_b64encode(
        b"We can quote 20 MT.\n\nOn Tue, someone wrote:\n> Previous message"
    ).decode()
    reply = normalize_inbound_reply(
        {
            "id": "gmail-1",
            "threadId": "thread-1",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Buyer <buyer@example.com>"},
                    {"name": "To", "value": "desk@agroverse.example"},
                    {"name": "Subject", "value": "Re: Rice inquiry"},
                    {"name": "Message-ID", "value": "<msg-1@example.com>"},
                ],
                "mimeType": "text/plain",
                "body": {"data": body},
            },
        },
        provider="gmail",
    )

    assert reply.thread_id == "thread-1"
    assert reply.provider_message_id == "gmail-1"
    assert reply.sender_name == "Buyer"
    assert reply.body_text == "We can quote 20 MT."


def test_reply_normalization_requires_a_valid_sender() -> None:
    with pytest.raises(ReplyNormalizationError):
        normalize_inbound_reply({"data": {"subject": "No sender"}}, provider="resend")


def test_gmail_adapter_creates_draft_and_never_calls_send(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer test-token"
        if request.url.path.endswith("/drafts"):
            return httpx.Response(200, json={"id": "draft-x", "message": {"id": "msg-x"}})
        return httpx.Response(200, json={"id": "msg-x", "threadId": "thread-x"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = GmailDraftAdapter("test-token", client=client)
    result = adapter.create_draft(to_email="test@example.invalid", subject="RFQ", text_body="Draft only")
    message = adapter.get_message(message_id="msg-x")

    assert result == {"draft_id": "draft-x", "message_id": "msg-x"}
    assert message["threadId"] == "thread-x"
    assert [request.method for request in requests] == ["POST", "GET"]
    assert all("/messages/send" not in str(request.url) for request in requests)
