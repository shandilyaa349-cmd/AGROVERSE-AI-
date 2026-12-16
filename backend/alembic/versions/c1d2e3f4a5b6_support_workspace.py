"""Extend private support requests and add the support knowledge base."""
import json
import uuid

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.services.support_knowledge_v1 import ARTICLES

revision = "c1d2e3f4a5b6"
down_revision = "9a1c2d3e4f50"
branch_labels = None
depends_on = None

U = postgresql.UUID(as_uuid=True)
TZ = sa.DateTime(timezone=True)
BYPASS = "current_setting('app.bypass_rls', true) = 'true'"
OWNER = ("EXISTS (SELECT 1 FROM support_requests r WHERE r.id = request_id "
         "AND r.organization_id::text = current_setting('app.current_org_id', true) "
         "AND r.user_id::text = current_setting('app.current_user_id', true))")
SELF = ("organization_id::text = current_setting('app.current_org_id', true) AND "
        "user_id::text = current_setting('app.current_user_id', true)")


def secure(table, read, write):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {table}_read ON {table} FOR SELECT USING (({BYPASS}) OR ({read}))")
    op.execute(f"CREATE POLICY {table}_write ON {table} FOR ALL USING (({BYPASS}) OR ({write})) "
               f"WITH CHECK (({BYPASS}) OR ({write}))")
    for role in ("agroverse", "agroverse_runtime"):
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
          GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role}; END IF; END $$""")


def upgrade():
    op.drop_constraint("ck_support_status", "support_requests", type_="check")
    op.execute("UPDATE support_requests SET status = 'in_progress' WHERE status = 'in_review'")
    op.add_column("support_requests", sa.Column("subject", sa.String(160), nullable=False, server_default="Support request"))
    op.add_column("support_requests", sa.Column("priority", sa.String(12), nullable=False, server_default="normal"))
    op.add_column("support_requests", sa.Column("assigned_to", U, sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("support_requests", sa.Column("feedback_type", sa.String(20)))
    op.add_column("support_requests", sa.Column("rating", sa.Integer))
    op.add_column("support_requests", sa.Column("first_response_at", TZ))
    op.add_column("support_requests", sa.Column("resolved_at", TZ))
    op.execute("UPDATE support_requests SET subject = initcap(topic) || ' support', "
               "first_response_at = CASE WHEN reply IS NOT NULL AND reply <> '' THEN updated_at END, "
               "resolved_at = CASE WHEN status = 'resolved' THEN updated_at END")
    op.create_check_constraint("ck_support_status", "support_requests",
                               "status IN ('open','in_progress','waiting_customer','resolved','closed')")
    op.create_check_constraint("ck_support_priority", "support_requests", "priority IN ('low','normal','high','urgent')")
    op.create_check_constraint("ck_support_rating", "support_requests", "rating IS NULL OR rating BETWEEN 1 AND 5")
    op.create_index("ix_support_queue", "support_requests", ["status", "created_at"])
    op.create_table("support_messages",
        sa.Column("id", U, primary_key=True),
        sa.Column("request_id", U, sa.ForeignKey("support_requests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("author_id", U, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("staff", sa.Boolean, nullable=False), sa.Column("internal", sa.Boolean, nullable=False),
        sa.Column("body", sa.Text, nullable=False), sa.Column("created_at", TZ, nullable=False))
    op.create_table("support_attachments",
        sa.Column("id", U, primary_key=True),
        sa.Column("request_id", U, sa.ForeignKey("support_requests.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("storage_key", sa.Text, nullable=False), sa.Column("filename", sa.String(160), nullable=False),
        sa.Column("content_type", sa.String(80), nullable=False), sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("created_at", TZ, nullable=False))
    op.execute("""INSERT INTO support_messages (id, request_id, author_id, staff, internal, body, created_at)
      SELECT gen_random_uuid(), id, NULL, true, false, reply, updated_at FROM support_requests
      WHERE reply IS NOT NULL AND reply <> ''""")
    op.create_table("support_articles",
        sa.Column("id", U, primary_key=True), sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("title", sa.String(180), nullable=False), sa.Column("category", sa.String(60), nullable=False),
        sa.Column("body", sa.Text, nullable=False), sa.Column("state", sa.String(20), nullable=False),
        sa.Column("audience", sa.String(20), nullable=False), sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_at", TZ, nullable=False))
    op.create_table("support_article_revisions",
        sa.Column("id", U, primary_key=True),
        sa.Column("article_id", U, sa.ForeignKey("support_articles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("revision", sa.Integer, nullable=False), sa.Column("snapshot", sa.Text, nullable=False),
        sa.Column("editor_id", U, sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("created_at", TZ, nullable=False))
    op.create_table("support_article_votes",
        sa.Column("id", U, primary_key=True),
        sa.Column("article_id", U, sa.ForeignKey("support_articles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", U, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", U, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("helpful", sa.Boolean, nullable=False),
        sa.UniqueConstraint("article_id", "user_id", "organization_id", name="uq_support_article_vote"))
    op.create_table("support_preferences",
        sa.Column("id", U, primary_key=True),
        sa.Column("user_id", U, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", U, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notifications_enabled", sa.Boolean, nullable=False),
        sa.UniqueConstraint("user_id", "organization_id", name="uq_support_preference"))
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    articles = sa.table("support_articles", sa.column("id", U), sa.column("slug"), sa.column("title"),
        sa.column("category"), sa.column("body"), sa.column("state"), sa.column("audience"),
        sa.column("revision"), sa.column("updated_at", TZ))
    revisions = sa.table("support_article_revisions", sa.column("id", U), sa.column("article_id", U),
        sa.column("revision"), sa.column("snapshot"), sa.column("created_at", TZ))
    for slug, title, category, body in ARTICLES:
        aid = uuid.uuid5(uuid.NAMESPACE_URL, "agroverse-support:" + slug)
        values = dict(slug=slug, title=title, category=category, body=body, state="published", audience="public", revision=1)
        op.bulk_insert(articles, [dict(id=aid, updated_at=now, **values)])
        op.bulk_insert(revisions, [dict(id=uuid.uuid4(), article_id=aid, revision=1,
                                       snapshot=json.dumps(values), created_at=now)])
    secure("support_messages", f"NOT internal AND ({OWNER})",
           f"NOT internal AND NOT staff AND ({OWNER}) AND author_id::text = current_setting('app.current_user_id', true)")
    secure("support_attachments", OWNER, OWNER)
    secure("support_articles", "state = 'published' AND audience = 'public'", "false")
    secure("support_article_revisions", "false", "false")
    secure("support_article_votes", SELF, SELF)
    secure("support_preferences", SELF, SELF)


def downgrade():
    for table in ("support_preferences", "support_article_votes", "support_article_revisions", "support_articles",
                  "support_attachments", "support_messages"):
        op.drop_table(table)
    op.drop_index("ix_support_queue", table_name="support_requests")
    op.drop_constraint("ck_support_rating", "support_requests", type_="check")
    op.drop_constraint("ck_support_priority", "support_requests", type_="check")
    op.drop_constraint("ck_support_status", "support_requests", type_="check")
    op.execute("UPDATE support_requests SET status = 'in_review' WHERE status IN ('in_progress','waiting_customer')")
    op.execute("UPDATE support_requests SET status = 'resolved' WHERE status = 'closed'")
    op.create_check_constraint("ck_support_status", "support_requests", "status IN ('open','in_review','resolved')")
    for col in ("resolved_at", "first_response_at", "rating", "feedback_type", "assigned_to", "priority", "subject"):
        op.drop_column("support_requests", col)
