"""Initialize a dedicated local vault key without displaying or replacing secrets."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
from app.core.config import get_settings


def main() -> None:
    settings = get_settings()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5439
    urls = [make_url(settings.DATABASE_URL), make_url(settings.DATABASE_ADMIN_URL)]
    if settings.APP_ENV.lower() != "development" or any(
        u.host not in {"localhost", "127.0.0.1", "::1"} or u.port != port for u in urls
    ):
        raise SystemExit("Vault initialization requires the configured local development database.")
    if settings.VAULT_MASTER_KEY:
        if len(settings.VAULT_MASTER_KEY.strip()) < 32 or settings.VAULT_MASTER_KEY == settings.JWT_SECRET_KEY:
            raise SystemExit("Use a distinct vault key of at least 32 characters.")
        return
    if "VAULT_MASTER_KEY" in os.environ:
        raise SystemExit("Unset the empty VAULT_MASTER_KEY environment override first.")
    target = root / "backend" / ".env"
    ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "--quiet", "--", "backend/.env"], check=False)
    if ignored.returncode != 0:
        raise SystemExit("Refusing to write a file not ignored by Git.")
    fd = os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as file:
        file.write("\n# Local credential encryption key. Keep private and back up securely.\n")
        file.write("VAULT_MASTER_KEY=" + secrets.token_urlsafe(48) + "\n")
    print("Initialized the local credential vault in ignored backend/.env.")


if __name__ == "__main__":
    main()
