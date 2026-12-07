"""Drop password hashes: sign-in is Google or Microsoft only.

Revision ID: 0011
Revises: 0010
"""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("admin_users", "password_hash")


def downgrade() -> None:
    # Restores the column empty; the dropped hashes can't come back.
    op.add_column(
        "admin_users",
        sa.Column("password_hash", sa.String(255), nullable=True),
    )
