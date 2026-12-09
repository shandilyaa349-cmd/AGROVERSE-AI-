# Demo data and credentials

Demo fixtures are a local/staging QA aid, not production data.

- Every fixture must carry `is_demo=true` and the UI/API must expose its demo status.
- `seed_demo_data()` is a no-op when `APP_ENV=production`.
- The seed password comes only from the private `DEMO_SEED_PASSWORD` environment value in local/staging. If it is omitted, a random password is generated; no fixed credential is published in the repository.
- Production startup rejects a non-empty `DEMO_SEED_PASSWORD`.
- Production registration rejects the reserved `agroverse.example` demo domain, production login rejects demo users/organizations, existing demo access tokens are denied, refresh sessions are denied, and recovery does not send messages for demo users.

For staging, use a separate secret-store value, rotate it after access changes, and never copy it into README files, screenshots, issue comments, frontend variables, or production secrets.
