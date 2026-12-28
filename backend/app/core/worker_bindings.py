"""Translate Cloudflare Hyperdrive bindings into database environment settings."""

import os
from urllib.parse import unquote, urlparse

SECURE_WORKER_ENVIRONMENTS = {"preview", "staging", "production"}


def _pg8000_url(value) -> str:
    return "postgresql+pg8000://" + str(value).split("://", 1)[1]


def load_database_bindings(env, environ: dict[str, str] | None = None) -> None:
    """Apply app and admin Hyperdrive bindings without merging their credentials.

    A dedicated ``HYPERDRIVE_ADMIN`` binding takes precedence for admin database
    operations. Without it, the runtime Hyperdrive connection is reused; trusted
    internal admin sessions use the app's transaction-scoped RLS context.
    """
    target = os.environ if environ is None else environ
    bindings = (
        ("HYPERDRIVE", "DATABASE_URL", "AGROVERSE_HYPERDRIVE_DATABASE_URL"),
        (
            "HYPERDRIVE_ADMIN",
            "DATABASE_ADMIN_URL",
            "AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL",
        ),
    )
    runtime_connection_string = None
    admin_connection_string = None
    for binding_name, setting_name, flag_name in bindings:
        binding = getattr(env, binding_name, None)
        connection_string = getattr(binding, "connectionString", None)
        target.pop(flag_name, None)
        if connection_string:
            target[setting_name] = _pg8000_url(connection_string)
            target[flag_name] = "1"
            if binding_name == "HYPERDRIVE":
                runtime_connection_string = connection_string
            elif binding_name == "HYPERDRIVE_ADMIN":
                admin_connection_string = connection_string

    if runtime_connection_string and not admin_connection_string:
        # Cloudflare Python Workers should use Hyperdrive for database access.
        # The runtime DB role has the required table grants; internal sessions
        # set the RLS bypass GUC explicitly for their bounded system operations.
        target["DATABASE_ADMIN_URL"] = target["DATABASE_URL"]
        target["AGROVERSE_HYPERDRIVE_ADMIN_DATABASE_URL"] = "1"


def validate_worker_bindings(env) -> None:
    """Fail closed when a Cloudflare deployment would fall back to local defaults.

    This check only runs for the Worker runtime. Local FastAPI development keeps
    its documented loopback defaults, while a public Worker must explicitly
    declare its environment, both database paths, and security/provider controls.
    """
    app_env = getattr(env, "APP_ENV", None)
    if app_env is None or not str(app_env).strip():
        raise RuntimeError(
            "Cloudflare Worker requires an APP_ENV binding; refusing local development defaults."
        )
    environment = str(app_env).strip().lower()
    if environment not in SECURE_WORKER_ENVIRONMENTS:
        raise RuntimeError(f"Cloudflare Worker APP_ENV must be staging or production, got '{environment}'.")

    missing = []
    offline_staging = environment == "staging" and str(
        getattr(env, "STAGING_OFFLINE_PROVIDERS", "")
    ).strip().lower() in {"1", "true", "yes", "on"}
    if offline_staging:
        required_controls = {
            "EMAIL_BACKEND": "disabled",
            "AI_PROVIDER": "deterministic",
            "AGROVERSE_AI_PROVIDER": "deterministic",
            "AGROVERSE_DISABLE_OLLAMA": "true",
            "ASK_ALLOW_PAID_PROVIDERS": "false",
            "OUTREACH_DELIVERY_ENABLED": "false",
            "ASK_OPTIONAL_INTEGRATIONS_ENABLED": "false",
            "TINYFISH_ENABLED": "false",
        }
        invalid = [name for name, value in required_controls.items()
                   if str(getattr(env, name, "")).strip().lower() != value]
        if invalid:
            raise RuntimeError("Offline staging controls are invalid: " + ", ".join(invalid))
    elif str(getattr(env, "STAGING_OFFLINE_PROVIDERS", "")).strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("STAGING_OFFLINE_PROVIDERS is restricted to staging.")
    provider_bindings = () if offline_staging else (
        "RESEND_API_KEY", "EMAIL_WEBHOOK_SECRET", "EMAIL_UNSUBSCRIBE_URL", "EMAIL_FROM",
        "EMAIL_DOMAIN_VERIFIED", "OPENAI_COMPAT_BASE_URL", "OPENAI_COMPAT_MODEL", "OPENAI_COMPAT_API_KEY",
    )
    for name in (
        "FRONTEND_URL",
        "CORS_ORIGINS",
        "JWT_SECRET_KEY",
        "VAULT_MASTER_KEY",
        "TURNSTILE_SITE_KEY",
        "TURNSTILE_SECRET_KEY",
        "EMAIL_BACKEND",
        "STORAGE_BACKEND",
        *provider_bindings,
    ):
        value = getattr(env, name, None)
        if value is None or not str(value).strip():
            missing.append(name)
    if missing:
        raise RuntimeError("Cloudflare Worker secure bindings are incomplete: " + ", ".join(missing))

    storage_backend = str(getattr(env, "STORAGE_BACKEND", "")).strip().lower()
    if storage_backend == "r2":
        if getattr(env, "PRIVATE_STORAGE", None) is None:
            raise RuntimeError("STORAGE_BACKEND=r2 requires the PRIVATE_STORAGE R2 binding.")
    elif storage_backend in {"s3", "minio"}:
        missing_s3 = [
            name
            for name in ("S3_BUCKET_NAME", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY")
            if not str(getattr(env, name, "") or "").strip()
        ]
        if missing_s3:
            raise RuntimeError("S3 storage bindings are incomplete: " + ", ".join(missing_s3))
    else:
        raise RuntimeError("Secure Worker STORAGE_BACKEND must be r2, s3, or minio.")

    runtime = getattr(env, "HYPERDRIVE", None)
    admin = getattr(env, "HYPERDRIVE_ADMIN", None)

    def database_role(binding, name):
        url = urlparse(str(getattr(binding, "connectionString", "") or "").strip())
        role = unquote(url.username or "").strip()
        if url.scheme not in {"postgres", "postgresql"} or not role or not url.hostname:
            raise RuntimeError(f"Cloudflare Worker requires a distinct {name} binding.")
        return role

    admin_role = database_role(admin, "HYPERDRIVE_ADMIN")
    if database_role(runtime, "HYPERDRIVE") == admin_role:
        raise RuntimeError("HYPERDRIVE_ADMIN must use a separate database role.")

    turnstile_enforce = getattr(env, "TURNSTILE_ENFORCE", None)
    if str(turnstile_enforce).strip().lower() not in {"1", "true", "yes", "on"}:
        raise RuntimeError("TURNSTILE_ENFORCE must be true in secure Worker environments.")
    fallback = getattr(env, "AI_ALLOW_DETERMINISTIC_FALLBACK", None)
    if str(fallback).strip().lower() in {"1", "true", "yes", "on"}:
        raise RuntimeError("AI_ALLOW_DETERMINISTIC_FALLBACK must be false in secure Worker environments.")
