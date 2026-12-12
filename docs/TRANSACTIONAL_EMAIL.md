# Transactional email

AGROVERSE keeps email delivery explicit:

- Development uses `EMAIL_BACKEND=local_inbox`. Recovery and trade notifications are written to `storage_data/email_inbox`; no external message is sent.
- Production must use an approved transactional provider. The current adapter supports Resend.
- Outreach drafts remain draft-only until a human explicitly approves each individual export or send. Configuring transactional email does not enable bulk outreach or cold calling.

## Production configuration

Set these server-side secrets and values after verifying the sending domain in Resend:

```dotenv
APP_ENV=production
EMAIL_BACKEND=resend
RESEND_API_KEY=re_...
EMAIL_FROM=notifications@your-verified-domain.com
EMAIL_REPLY_TO=trade-desk@your-verified-domain.com
EMAIL_DOMAIN_VERIFIED=true
EMAIL_WEBHOOK_SECRET=<Resend webhook signing secret, whsec_...>
EMAIL_UNSUBSCRIBE_URL=https://your-domain.example/email/unsubscribe
```

The provider webhook must send bounce, complaint, spam, and unsubscribe events to:

```text
POST /api/v1/email/webhooks/resend
```

Resend sends Svix `svix-id`, `svix-timestamp`, and `svix-signature` headers. The endpoint verifies the signature over the original raw request body and rejects signatures outside a five-minute replay window before parsing or processing the event. Do not configure a generic shared-header token here. Verified bounce, complaint, spam, and unsubscribe events are stored in `email_suppressions`, and future Resend sends to those addresses fail closed with `suppressed` status. The signing secret and API key are never returned by the status endpoint.

An admin or moderator can check readiness at `GET /api/v1/email/status`. A production local-inbox configuration is reported as blocked; it is never silently treated as delivered email.

Before enabling production delivery, verify the sender domain, webhook delivery, unsubscribe destination, bounce/complaint handling, provider terms, and domain reputation. Local tests do not send real email.
