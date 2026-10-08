"""Add titles and storage metadata for ingested documents."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a112d9c4e2f0"
down_revision: Union[str, None] = "b06c5ea88b87"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("title", sa.String(length=1024), nullable=True))
    op.add_column("documents", sa.Column("storage_uri", sa.Text(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("documents", "metadata")
    op.drop_column("documents", "storage_uri")
    op.drop_column("documents", "title")
