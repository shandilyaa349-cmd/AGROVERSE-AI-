"""Cloudflare Python Worker entrypoint for the AGROVERSE FastAPI application."""

import os

from workers import WorkerEntrypoint, asgi
from workers import env as worker_env

from app.core.worker_bindings import load_database_bindings, validate_worker_bindings

os.environ.setdefault("MONITOR_SCHEDULER_ENABLED", "false")
os.environ.setdefault("AGROVERSE_SKIP_DEMO_SEED", "true")
os.environ.setdefault("AGROVERSE_WORKER_RUNTIME", "1")

_SCALAR_BINDINGS = (
    "STAGING_OFFLINE_PROVIDERS", "AGROVERSE_SKIP_DEMO_SEED", "AGROVERSE_DISABLE_OLLAMA", "ASK_ALLOW_PAID_PROVIDERS",
    "OUTREACH_DELIVERY_ENABLED", "AGROVERSE_AI_PROVIDER", "EMAIL_DOMAIN_VERIFIED",
    "APP_ENV", "DEBUG", "FRONTEND_URL", "CORS_ORIGINS", "DATABASE_URL",
    "DATABASE_ADMIN_URL", "JWT_SECRET_KEY", "GEMINI_API_KEY",
    "RESEND_API_KEY", "EMAIL_BACKEND", "EMAIL_FROM", "EMAIL_REPLY_TO",
    "EMAIL_WEBHOOK_SECRET",
    "EMAIL_UNSUBSCRIBE_URL", "STORAGE_BACKEND",
    "S3_ENDPOINT_URL", "S3_BUCKET_NAME", "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY", "S3_REGION", "TURNSTILE_SITE_KEY",
    "TURNSTILE_SECRET_KEY", "TURNSTILE_ENFORCE", "DEMO_SEED_PASSWORD",
    "VAULT_MASTER_KEY",
    "ASK_OPTIONAL_INTEGRATIONS_ENABLED", "TINYFISH_ENABLED", "TINYFISH_MODE",
    "TINYFISH_API_KEY", "TINYFISH_TIMEOUT_SECONDS", "TINYFISH_RESEARCH_URL",
    "TINYFISH_SEARCH_URL", "TINYFISH_FETCH_URL", "TINYFISH_BROWSER_URL",
    "AI_PROVIDER", "AGROVERSE_AI_PROVIDER", "OPENAI_COMPAT_BASE_URL",
    "OPENAI_COMPAT_MODEL", "OPENAI_COMPAT_API_KEY", "AI_ALLOW_DETERMINISTIC_FALLBACK",
    "TURNSTILE_MODE", "TURNSTILE_FAIL_CLOSED", "S3_PRESIGNED_URL_TTL_SECONDS",
    "MAX_UPLOAD_BYTES", "MONITOR_SCHEDULER_ENABLED", "SCHEDULER_MAX_JOBS_PER_TICK",
    "SCHEDULER_MAX_MONITOR_RULES_PER_TICK", "ASK_MCP_CLIENT_ENABLED", "ASK_MCP_SERVER_ENABLED",
    "OLLAMA_BASE_URL", "OLLAMA_MODEL", "SEARXNG_BASE_URL",
    "ASK_EMBEDDING_PROVIDER", "ASK_EMBEDDING_MODEL", "ASK_EMBEDDING_BASE_URL",
    "ASK_EMBEDDING_API_KEY",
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
        validate_worker_bindings(self.env)
        _load_runtime_settings(self.env)
        if not _runtime_configured:
            from app.core.config import get_settings, validate_production_configuration
            from app.core.database import configure_engines

            get_settings.cache_clear()
            validate_production_configuration(get_settings())
            configure_engines()
            _runtime_configured = True

    async def fetch(self, request):
        self._configure()

        return await asgi.fetch(app, request, self.env, self.ctx)

    async def scheduled(self, controller=None, env=None, ctx=None):
        """Run durable ASK jobs and monitor maintenance from a Cloudflare Cron trigger.

        Jobs are claimed with a PostgreSQL lease, retried with bounded backoff,
        and marked failed after the existing maximum-attempt policy. This keeps
        long work out of the originating HTTP request and allows another tick to
        recover an interrupted lease.
        """
        self._configure()
        from app.core.config import get_settings
        from app.services.scheduler_tick import run_scheduler_tick

        settings = get_settings()
        result = run_scheduler_tick(
            max_jobs=max(1, int(settings.SCHEDULER_MAX_JOBS_PER_TICK)),
            max_monitor_rules=max(0, int(settings.SCHEDULER_MAX_MONITOR_RULES_PER_TICK))
            if settings.MONITOR_SCHEDULER_ENABLED else 0,
        )
        import logging

        logging.getLogger("agroverse.worker").info(
            "Cloudflare scheduler tick completed",
            extra={"jobs_processed": result["jobs_processed"], "monitor_rules_processed": result["monitor_rules_processed"]},
        )
