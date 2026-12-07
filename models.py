from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, ForeignKeyConstraint, Uuid, Index
from sqlalchemy.dialects.postgresql import JSONB
from pgvector.sqlalchemy import VECTOR
from uuid import UUID

class Base(DeclarativeBase):
    pass

class Backpack(Base):
    __tablename__ = "backpacks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(nullable=False)
    

class BackpackItem(Base):
    __tablename__ = "backpack_items"

    __table_args__ = (
        UniqueConstraint("backpack_id", "item_id", name="uq_backpack_items_backpack_item"),
        CheckConstraint("quantity > 0", name="ck_backpack_items_quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    backpack_id: Mapped[int] = mapped_column(ForeignKey("backpacks.id"), nullable=False)
    item_id: Mapped[str] = mapped_column(nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    attributes: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)

class Document(Base):
    __tablename__ = "documents"

    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "published_revision_id"],
            ["document_revisions.document_id", "document_revisions.id"],
            name="fk_documents_published_revision",
            use_alter=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement="ignore_fk")
    slug: Mapped[str] = mapped_column(nullable=False, unique=True)
    published_revision_id: Mapped[int | None] = mapped_column(nullable=True)


class DocumentRevision(Base):
    __tablename__ = "document_revisions"

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "revision_number",
            name="uq_document_revisions_document_number",
        ),
        UniqueConstraint(
            "document_id",
            "id",
            name="uq_document_revisions_document_id_id",
       ),
        CheckConstraint(
            "month BETWEEN 1 AND 12",
            name="ck_document_revisions_month",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    revision_number: Mapped[int] = mapped_column(nullable=False)
    month: Mapped[int] = mapped_column(nullable=False)
    source_markdown: Mapped[str] = mapped_column(Text, nullable=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    __table_args__ = (
        UniqueConstraint(
            "document_revision_id",
            "section_id",
            "chunk_index",
            name="uq_document_chunks_revision_index",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_chunk_index_non_negative",
        ),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_revision_id: Mapped[int] = mapped_column(ForeignKey("document_revisions.id"))
    section_id: Mapped[str] = mapped_column(nullable=False)
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(1024), nullable=True)

class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_ingestion_jobs_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    doc_id: Mapped[str] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)