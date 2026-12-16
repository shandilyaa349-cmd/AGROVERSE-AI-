"""Measure query plans in a disposable loopback PostgreSQL database."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))
    from app.core.config import get_settings

    settings = get_settings()
    runtime = make_url(settings.DATABASE_URL)
    admin = make_url(settings.DATABASE_ADMIN_URL)
    for url in (runtime, admin):
        if url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("Only loopback PostgreSQL is permitted")
    name = "agro_perf_qa_" + uuid.uuid4().hex
    control = create_engine(admin.set(database="postgres"), isolation_level="AUTOCOMMIT")
    target = admin.set(database=name)
    env = {**os.environ, "APP_ENV": "test", "AGROVERSE_SKIP_DEMO_SEED": "1",
           "DATABASE_URL": runtime.set(database=name).render_as_string(hide_password=False),
           "DATABASE_ADMIN_URL": target.render_as_string(hide_password=False),
           "EMAIL_BACKEND": "local_inbox", "MONITOR_SCHEDULER_ENABLED": "false"}
    created = False
    engine = None
    try:
        with control.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        created = True
        # Seed with the current ORM models against the current schema.
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       cwd=root / "backend", env=env, check=True, capture_output=True)
        engine = create_engine(target)
        # A synthetic organization and user are created by the normal demo fixture.
        seed_code = """
from app.core.database import AdminSessionLocal
from app.services.seed import seed_demo_data
with AdminSessionLocal() as db:
    seed_demo_data(db)
"""
        subprocess.run([sys.executable, "-c", seed_code], cwd=root / "backend",
                       env=env, check=True, capture_output=True)
        with engine.begin() as conn:
            org = conn.execute(text("SELECT id FROM organizations ORDER BY id LIMIT 1")).scalar_one()
            user = conn.execute(text("SELECT id FROM users ORDER BY id LIMIT 1")).scalar_one()
            conv = uuid.uuid4()
            conn.execute(text("""INSERT INTO ask_conversations
                (id, organization_id, user_id, title, default_mode, default_depth, context_json, created_at, updated_at)
                VALUES (:id, :org, :user, 'Synthetic performance test', 'auto', 'standard', '{}', now(), now())"""),
                         {"id": conv, "org": org, "user": user})
            conn.execute(text("""INSERT INTO ask_messages
                (id, conversation_id, organization_id, role, content, attachments_json, citations_json, created_at)
                SELECT gen_random_uuid(), :conv, :org, 'user', 'Synthetic message', '[]', '[]',
                       now() - (n / 10000) * interval '1 second'
                FROM generate_series(1, 30000) AS n"""), {"conv": conv, "org": org})
            conn.execute(text("ANALYZE ask_messages"))
            query = """EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
                SELECT id, created_at FROM ask_messages
                WHERE conversation_id = :conv AND organization_id = :org
                ORDER BY created_at DESC, id DESC LIMIT 50"""
            before = conn.execute(text(query), {"conv": conv, "org": org}).scalar_one()[0]
            conn.execute(text("CREATE INDEX ix_perf_message_cursor ON ask_messages (conversation_id, created_at DESC, id DESC)"))
            conn.execute(text("ANALYZE ask_messages"))
            after = conn.execute(text(query), {"conv": conv, "org": org}).scalar_one()[0]
            conn.execute(text("""INSERT INTO products
                (id, company_id, organization_id, title, slug, category_slug, hs_code,
                 origin_country, destination_markets, moq, unit, availability_status,
                 certifications, moderation_status, is_demo, created_at, updated_at)
                SELECT gen_random_uuid(), p.company_id, p.organization_id, 'Synthetic product ' || n,
                       'perf-product-' || n, CASE WHEN n % 5 = 0 THEN 'rice' ELSE 'spices' END,
                       p.hs_code, 'India', '[]', 1, 'MT', 'in_stock', '[]', 'approved', true,
                       now() - n * interval '1 second', now()
                FROM (SELECT * FROM products ORDER BY id LIMIT 1) p
                CROSS JOIN generate_series(1, 30000) n"""))
            conn.execute(text("ANALYZE products"))
            product_query = """EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
                SELECT p.id FROM products p JOIN companies c ON c.id = p.company_id
                WHERE p.category_slug = 'rice' AND p.moderation_status = 'approved'
                  AND c.moderation_status = 'approved'
                ORDER BY p.created_at DESC, p.id ASC LIMIT 20"""
            product_before = conn.execute(text(product_query)).scalar_one()[0]
            conn.execute(text("""CREATE INDEX ix_perf_products_category_newest
                ON products (category_slug, moderation_status, created_at DESC, id ASC)"""))
            conn.execute(text("ANALYZE products"))
            product_after = conn.execute(text(product_query)).scalar_one()[0]
        output = {"conditions": "30,000 synthetic messages in one conversation, warm local PostgreSQL",
                  "before": before, "after": after,
                  "product_before": product_before, "product_after": product_after}
        out = Path(os.environ.get("PERF_QUERY_PLAN_OUTPUT", root / "artifacts" / "performance" / "query-plans.json"))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(output, indent=2), encoding="utf-8")
        # Verify the actual migration and downgrade on the same disposable database.
        with engine.begin() as conn:
            conn.execute(text("DROP INDEX ix_perf_message_cursor"))
            conn.execute(text("DROP INDEX ix_perf_products_category_newest"))
        for action, revision in (("downgrade", "-1"), ("upgrade", "head")):
            subprocess.run([sys.executable, "-m", "alembic", action, revision],
                           cwd=root / "backend", env=env, check=True, capture_output=True)
        print("Query plans saved to", out)
        print("Execution ms", before["Execution Time"], "->", after["Execution Time"])
        print("Product execution ms", product_before["Execution Time"], "->", product_after["Execution Time"])
    finally:
        if engine:
            engine.dispose()
        if created:
            assert name.startswith("agro_perf_qa_") and len(name) == 45
            with control.connect() as conn:
                conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        control.dispose()


if __name__ == "__main__":
    main()
