"""Cloudflare Python Worker entrypoint for the AGROVERSE FastAPI application."""

import os

from workers import WorkerEntrypoint, asgi
from workers import env as worker_env

from app.core.config import Settings
from app.core.worker_bindings import load_database_bindings, validate_worker_bindings

os.environ.setdefault("MONITOR_SCHEDULER_ENABLED", "false")
os.environ.setdefault("AGROVERSE_SKIP_DEMO_SEED", "true")
os.environ.setdefault("AGROVERSE_WORKER_RUNTIME", "1")

# Dynamically forward every declared scalar Setting from Worker env bindings so
# new API keys or security knobs are never silently dropped on Worker runtimes.
_SCALAR_BINDINGS = tuple(dict.fromkeys((
    *Settings.model_fields.keys(),
    "AGROVERSE_DISABLE_OLLAMA",
    "AGROVERSE_AI_PROVIDER",
    "TURNSTILE_MODE",
    "TURNSTILE_FAIL_CLOSED",
)))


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
