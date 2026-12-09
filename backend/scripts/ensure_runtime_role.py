"""Create or harden the PostgreSQL runtime role before migrations run in Docker."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings


def main() -> None:
    settings = get_settings()
    app_url = make_url(settings.DATABASE_URL)
    admin_engine = create_engine(settings.DATABASE_ADMIN_URL, pool_pre_ping=True)
    role_name = app_url.username
    database_name = app_url.database
    password = app_url.password
    if not role_name or not database_name or password is None:
        raise RuntimeError("DATABASE_URL must include an application role, password, and database")

    with admin_engine.begin() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :role_name"),
            {"role_name": role_name},
        ).scalar()
        if exists:
            conn.exec_driver_sql(
                f'ALTER ROLE "{role_name.replace(chr(34), chr(34) * 2)}" '
                "WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
            )
            conn.exec_driver_sql(
                f'ALTER ROLE "{role_name.replace(chr(34), chr(34) * 2)}" '
                "PASSWORD %s",
                (password,),
            )
        else:
            quoted_role = f'"{role_name.replace(chr(34), chr(34) * 2)}"'
            conn.exec_driver_sql(
                f"CREATE ROLE {quoted_role} LOGIN PASSWORD %s "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
                (password,),
            )
        conn.exec_driver_sql(
            f'GRANT CONNECT ON DATABASE "{database_name.replace(chr(34), chr(34) * 2)}" '
            f'TO "{role_name.replace(chr(34), chr(34) * 2)}"',
        )
        conn.exec_driver_sql(
            f'GRANT USAGE, CREATE ON SCHEMA public TO "{role_name.replace(chr(34), chr(34) * 2)}"',
        )


if __name__ == "__main__":
    main()
