"""add chunk embeddings

Revision ID: 0f94a5414b6f
Revises: a287441decfe
Create Date: 2026-12-03 02:23:08.898280

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR


# revision identifiers, used by Alembic.
revision: str = '0f94a5414b6f'
down_revision: Union[str, Sequence[str], None] = 'a287441decfe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """启用 pgvector 扩展，为手册片段添加可空的 1024 维向量列。"""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "document_chunks",
        sa.Column("embedding", VECTOR(1024), nullable=True),
    )


def downgrade() -> None:
    """移除片段的向量列，保留数据库中的 pgvector 扩展。"""
    op.drop_column("document_chunks", "embedding")
