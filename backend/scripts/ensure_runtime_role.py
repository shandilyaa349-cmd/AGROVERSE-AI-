"""Create or harden the PostgreSQL runtime role before migrations run in Docker."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings


def main() -> None:
    settings = get_settings()
    app_url = make_url(settings.DATABASE_URL)
    admin_engine = create_engine(settings.DATABASE_ADMIN_URL, pool_pre_ping=True, hide_parameters=True)
    role_name = app_url.username
    database_name = app_url.database
    password = app_url.password
    if not role_name or not database_name or password is None:
        raise RuntimeError("DATABASE_URL must include an application role, password, and database")

    with admin_engine.begin() as conn:
        migration_owner = conn.execute(text("SELECT current_user")).scalar_one()
        exists = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :role_name"),
            {"role_name": role_name},
        ).scalar()
        quoted_role = f'"{role_name.replace(chr(34), chr(34) * 2)}"'
        if exists:
            conn.exec_driver_sql(
                f"ALTER ROLE {quoted_role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
            )
        else:
            conn.exec_driver_sql(
                f"CREATE ROLE {quoted_role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
            )
        # PostgreSQL utility statements do not accept extended-protocol parameters
        # in PASSWORD clauses. Keep the secret bound and quote it inside PostgreSQL.
        conn.execute(text(
            "SELECT set_config('agroverse.setup_role', :role, true), "
            "set_config('agroverse.setup_password', :password, true)"
        ), {"role": role_name, "password": password})
        conn.execute(text("""DO $role$ BEGIN
            EXECUTE format('ALTER ROLE %I PASSWORD %L',
                current_setting('agroverse.setup_role'), current_setting('agroverse.setup_password'));
            END $role$"""))
        conn.exec_driver_sql(
            f'GRANT CONNECT ON DATABASE "{database_name.replace(chr(34), chr(34) * 2)}" '
            f'TO "{role_name.replace(chr(34), chr(34) * 2)}"',
        )
        conn.exec_driver_sql(
            f'GRANT USAGE ON SCHEMA public TO "{role_name.replace(chr(34), chr(34) * 2)}"',
        )
        quoted_role = f'"{role_name.replace(chr(34), chr(34) * 2)}"'
        quoted_owner = f'"{migration_owner.replace(chr(34), chr(34) * 2)}"'
        conn.exec_driver_sql(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted_role}"
        )
        conn.exec_driver_sql(
            f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {quoted_role}"
        )
        conn.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_owner} IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted_role}"
        )
        conn.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_owner} IN SCHEMA public "
            f"GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {quoted_role}"
        )


if __name__ == "__main__":
    main()
