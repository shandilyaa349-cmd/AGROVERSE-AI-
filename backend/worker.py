"""Cloudflare Python Worker entrypoint for the AGROVERSE FastAPI application."""

import os

from workers import WorkerEntrypoint, asgi
from workers import env as worker_env

from app.core.worker_bindings import load_database_bindings

os.environ.setdefault("MONITOR_SCHEDULER_ENABLED", "false")
os.environ.setdefault("AGROVERSE_SKIP_DEMO_SEED", "true")
os.environ.setdefault("AGROVERSE_WORKER_RUNTIME", "1")

_SCALAR_BINDINGS = (
    "APP_ENV", "DEBUG", "FRONTEND_URL", "CORS_ORIGINS", "DATABASE_URL",
    "DATABASE_ADMIN_URL", "JWT_SECRET_KEY", "GEMINI_API_KEY",
    "RESEND_API_KEY", "EMAIL_BACKEND", "EMAIL_FROM", "EMAIL_REPLY_TO",
    "EMAIL_DOMAIN_VERIFIED", "EMAIL_WEBHOOK_SECRET",
    "EMAIL_UNSUBSCRIBE_URL", "STORAGE_BACKEND",
    "S3_ENDPOINT_URL", "S3_BUCKET_NAME", "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY", "S3_REGION", "TURNSTILE_SITE_KEY",
    "TURNSTILE_SECRET_KEY", "TURNSTILE_ENFORCE", "DEMO_SEED_PASSWORD",
    "VAULT_MASTER_KEY",
    "ASK_OPTIONAL_INTEGRATIONS_ENABLED", "TINYFISH_ENABLED", "TINYFISH_MODE",
    "TINYFISH_API_KEY", "TINYFISH_TIMEOUT_SECONDS", "TINYFISH_RESEARCH_URL",
    "TINYFISH_SEARCH_URL", "TINYFISH_FETCH_URL", "TINYFISH_BROWSER_URL",
    "AGROVERSE_AI_PROVIDER", "OPENAI_COMPAT_BASE_URL",
    "OPENAI_COMPAT_MODEL", "OPENAI_COMPAT_API_KEY",
)


def _load_scalar_settings(env) -> None:
    for name in _SCALAR_BINDINGS:
        value = getattr(env, name, None)
        if value is not None:
            if name in ("DATABASE_URL", "DATABASE_ADMIN_URL"):
                value = str(value).replace("postgresql://", "postgresql+pg8000://", 1)
            os.environ[name] = str(value)


# Scalar vars/secrets are safe to read during module initialization. Hyperdrive
# is intentionally read only inside the request handler.
_load_scalar_settings(worker_env)
from app.main import app  # noqa: E402 - Worker bindings must load before importing the app.

_runtime_configured = False


def _load_runtime_settings(env) -> None:
    """Bridge Worker bindings into the existing pydantic-settings app."""
    _load_scalar_settings(env)
    load_database_bindings(env)


class Default(WorkerEntrypoint):
    def _configure(self):
        global _runtime_configured
        _load_runtime_settings(self.env)
        if not _runtime_configured:
            from app.core.config import get_settings
            from app.core.database import configure_engines

            get_settings.cache_clear()
            configure_engines()
            _runtime_configured = True

    async def fetch(self, request):
        self._configure()

        return await asgi.fetch(app, request, self.env, self.ctx)
