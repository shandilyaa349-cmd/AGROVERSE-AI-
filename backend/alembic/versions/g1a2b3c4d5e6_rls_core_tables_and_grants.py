"""Enable FORCE RLS and least-privilege grants on core auth/org/audit tables.

Hardens:
- users, organizations, memberships, refresh_tokens, password_reset_tokens, audit_logs
- order_reviews.order_reviews_update_admin explicit WITH CHECK
- revokes unnecessary runtime privileges on alembic_version, users, organizations
"""

from alembic import op

revision = "g1a2b3c4d5e6"
down_revision = "f8b9c0d1e2f3"
branch_labels = None
depends_on = None

RUNTIME_ROLES = ("agroverse", "agroverse_runtime", "agroverse_test")
CORE_TABLES = (
    "users",
    "organizations",
    "memberships",
    "refresh_tokens",
    "password_reset_tokens",
    "audit_logs",
)

BYPASS = "current_setting('app.bypass_rls', true) = 'true'"
UID = "NULLIF(current_setting('app.current_user_id', true), '')"
OID = "NULLIF(current_setting('app.current_org_id', true), '')"
STAFF = "current_setting('app.current_role', true) IN ('admin', 'moderator')"


def _exec_for_runtime_roles(statement_template: str) -> None:
    for role in RUNTIME_ROLES:
        stmt = statement_template.format(role=role)
        op.execute(
            f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    {stmt};
                END IF;
            END $$"""
        )


def upgrade() -> None:
    for table in CORE_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    # 1. memberships (non-recursive; referenced safely by users_select)
    op.execute(
        f"""CREATE POLICY memberships_select ON memberships FOR SELECT USING (
            {BYPASS} OR {STAFF} OR organization_id::text = {OID} OR user_id::text = {UID}
        )"""
    )
    op.execute(f"CREATE POLICY memberships_insert ON memberships FOR INSERT WITH CHECK ({BYPASS})")
    op.execute(
        f"""CREATE POLICY memberships_update ON memberships FOR UPDATE
            USING ({BYPASS} OR organization_id::text = {OID})
            WITH CHECK ({BYPASS} OR organization_id::text = {OID})"""
    )
    op.execute(
        f"""CREATE POLICY memberships_delete ON memberships FOR DELETE
            USING ({BYPASS} OR organization_id::text = {OID})"""
    )

    # 2. users (teammate SELECT allowed for GET /billing/seats; no recursion into memberships)
    op.execute(
        f"""CREATE POLICY users_select ON users FOR SELECT USING (
            {BYPASS}
            OR {STAFF}
            OR id::text = {UID}
            OR EXISTS (
                SELECT 1 FROM memberships m
                WHERE m.user_id = users.id AND m.organization_id::text = {OID}
            )
        )"""
    )
    op.execute(f"CREATE POLICY users_insert ON users FOR INSERT WITH CHECK ({BYPASS})")
    op.execute(
        f"""CREATE POLICY users_update ON users FOR UPDATE
            USING ({BYPASS} OR id::text = {UID})
            WITH CHECK ({BYPASS} OR id::text = {UID})"""
    )
    op.execute(f"CREATE POLICY users_delete ON users FOR DELETE USING ({BYPASS})")

    # 3. organizations
    op.execute(
        f"""CREATE POLICY organizations_select ON organizations FOR SELECT USING (
            {BYPASS} OR {STAFF} OR id::text = {OID}
        )"""
    )
    op.execute(f"CREATE POLICY organizations_insert ON organizations FOR INSERT WITH CHECK ({BYPASS})")
    op.execute(
        f"""CREATE POLICY organizations_update ON organizations FOR UPDATE
            USING ({BYPASS} OR id::text = {OID})
            WITH CHECK ({BYPASS} OR id::text = {OID})"""
    )
    op.execute(f"CREATE POLICY organizations_delete ON organizations FOR DELETE USING ({BYPASS})")

    # 4. refresh_tokens (own user or auth bypass only; zero anonymous access)
    refresh_pred = f"({BYPASS} OR user_id::text = {UID})"
    op.execute(f"CREATE POLICY refresh_tokens_select ON refresh_tokens FOR SELECT USING {refresh_pred}")
    op.execute(f"CREATE POLICY refresh_tokens_insert ON refresh_tokens FOR INSERT WITH CHECK {refresh_pred}")
    op.execute(
        f"""CREATE POLICY refresh_tokens_update ON refresh_tokens FOR UPDATE
            USING {refresh_pred} WITH CHECK {refresh_pred}"""
    )
    op.execute(f"CREATE POLICY refresh_tokens_delete ON refresh_tokens FOR DELETE USING {refresh_pred}")

    # 5. password_reset_tokens (auth bypass only)
    op.execute(f"CREATE POLICY password_reset_tokens_select ON password_reset_tokens FOR SELECT USING ({BYPASS})")
    op.execute(f"CREATE POLICY password_reset_tokens_insert ON password_reset_tokens FOR INSERT WITH CHECK ({BYPASS})")
    op.execute(
        f"""CREATE POLICY password_reset_tokens_update ON password_reset_tokens FOR UPDATE
            USING ({BYPASS}) WITH CHECK ({BYPASS})"""
    )
    op.execute(f"CREATE POLICY password_reset_tokens_delete ON password_reset_tokens FOR DELETE USING ({BYPASS})")

    # 6. audit_logs (append-only already enforced by trigger + revoked UPDATE/DELETE)
    op.execute(
        f"""CREATE POLICY audit_logs_select ON audit_logs FOR SELECT USING (
            {BYPASS} OR {STAFF} OR actor_org_id::text = {OID}
        )"""
    )
    op.execute(
        f"""CREATE POLICY audit_logs_insert ON audit_logs FOR INSERT WITH CHECK (
            {BYPASS}
            OR (actor_org_id IS NULL AND {OID} IS NULL)
            OR actor_org_id::text = {OID}
        )"""
    )

    # 7. Explicit WITH CHECK on order_reviews_update_admin
    op.execute("DROP POLICY IF EXISTS order_reviews_update_admin ON order_reviews")
    op.execute(
        f"""CREATE POLICY order_reviews_update_admin ON order_reviews FOR UPDATE
            USING ({BYPASS} OR {STAFF})
            WITH CHECK ({BYPASS} OR {STAFF})"""
    )

    # 8. Least-privilege runtime grants
    _exec_for_runtime_roles("REVOKE ALL ON TABLE alembic_version, billing_webhooks, email_suppressions, webhook_receipts FROM {role}")
    _exec_for_runtime_roles("REVOKE UPDATE, DELETE ON TABLE audit_logs FROM {role}")
    _exec_for_runtime_roles("REVOKE DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLE users, organizations FROM {role}")
    _exec_for_runtime_roles(
        "REVOKE TRUNCATE, REFERENCES, TRIGGER ON TABLE memberships, refresh_tokens, password_reset_tokens, audit_logs FROM {role}"
    )


def downgrade() -> None:
    _exec_for_runtime_roles("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE alembic_version TO {role}")
    _exec_for_runtime_roles("GRANT DELETE ON TABLE users, organizations TO {role}")

    op.execute("DROP POLICY IF EXISTS order_reviews_update_admin ON order_reviews")
    op.execute(
        f"""CREATE POLICY order_reviews_update_admin ON order_reviews FOR UPDATE
            USING ({BYPASS} OR {STAFF})"""
    )

    for table, names in (
        ("audit_logs", ("audit_logs_select", "audit_logs_insert")),
        (
            "password_reset_tokens",
            (
                "password_reset_tokens_select",
                "password_reset_tokens_insert",
                "password_reset_tokens_update",
                "password_reset_tokens_delete",
            ),
        ),
        (
            "refresh_tokens",
            ("refresh_tokens_select", "refresh_tokens_insert", "refresh_tokens_update", "refresh_tokens_delete"),
        ),
        (
            "organizations",
            ("organizations_select", "organizations_insert", "organizations_update", "organizations_delete"),
        ),
        ("users", ("users_select", "users_insert", "users_update", "users_delete")),
        ("memberships", ("memberships_select", "memberships_insert", "memberships_update", "memberships_delete")),
    ):
        for name in names:
            op.execute(f"DROP POLICY IF EXISTS {name} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
