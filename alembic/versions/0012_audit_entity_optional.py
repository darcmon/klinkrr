"""Allow audit entries without an entity, such as failed sign-ins.

Revision ID: 0012
Revises: 0011
"""

from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("audit_logs", "entity_id", existing_type=UUID(), nullable=True)


def downgrade() -> None:
    # Entries without an entity can't satisfy NOT NULL; drop them first.
    op.execute("DELETE FROM audit_logs WHERE entity_id IS NULL")
    op.alter_column("audit_logs", "entity_id", existing_type=UUID(), nullable=False)
