"""Let admin requests read every user's daily usage (and nothing else).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Permissive policies combine with OR: rows stay owner-only, except that a
    # transaction scoped for the admin usage overview may also read them. Documents,
    # chunks and conversations get no such policy, so admins never see content.
    op.execute(
        "CREATE POLICY usage_daily_admin_read ON usage_daily FOR SELECT "
        "USING (current_setting('app.usage_admin', true) = 'on')"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS usage_daily_admin_read ON usage_daily")
