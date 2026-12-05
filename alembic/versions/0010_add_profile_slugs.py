"""Add a permanent public profile address to users.

Revision ID: 0010
Revises: 0009
"""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "admin_users",
        sa.Column("profile_slug", sa.String(100), nullable=True),
    )
    op.create_unique_constraint(
        "uq_admin_users_profile_slug", "admin_users", ["profile_slug"]
    )


def downgrade() -> None:
    claimed = op.get_bind().execute(
        sa.text("SELECT 1 FROM admin_users WHERE profile_slug IS NOT NULL LIMIT 1")
    ).first()
    if claimed is not None:
        raise RuntimeError(
            "Cannot remove profile addresses while any are claimed: they are "
            "permanent public URLs. No data was changed."
        )

    op.drop_constraint("uq_admin_users_profile_slug", "admin_users", type_="unique")
    op.drop_column("admin_users", "profile_slug")
