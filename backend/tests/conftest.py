"""Private test fixture configuration; never used by production processes."""

import os
import secrets

os.environ.setdefault("DEMO_SEED_PASSWORD", f"pytest-{secrets.token_urlsafe(24)}")
