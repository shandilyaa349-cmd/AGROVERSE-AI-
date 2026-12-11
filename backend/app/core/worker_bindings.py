"""Translate Cloudflare Hyperdrive bindings into database environment settings."""

import os


def _pg8000_url(value) -> str:
    return str(value).replace("postgresql://", "postgresql+pg8000://", 1)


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
