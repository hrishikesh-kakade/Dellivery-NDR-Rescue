"""Partly collected details (encrypted), so a restart keeps them."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE cases ADD COLUMN draft text")


def downgrade() -> None:
    op.execute("ALTER TABLE cases DROP COLUMN draft")
