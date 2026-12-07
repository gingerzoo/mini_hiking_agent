import os

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.engine import Engine

from ingest import embed_text
from models import Document, DocumentChunk, DocumentRevision

import argparse


def prepare_revision_embeddings(
    engine: Engine, doc_id: str, revision_number: int
) -> dict[int, list[float]]:
    """读取指定修订缺向量的片段，返回片段 ID 和生成的向量。"""
    statement = (
        select(DocumentChunk.id, DocumentChunk.content)
        .join_from(
            DocumentChunk,
            DocumentRevision,
            DocumentChunk.document_revision_id == DocumentRevision.id,
        )
        .join(Document, DocumentRevision.document_id == Document.id)
        .where(
            Document.slug == doc_id,
            DocumentRevision.revision_number == revision_number,
            DocumentChunk.embedding.is_(None),
        )
    )

    with Session(engine) as session:
        chunks = session.execute(statement).all()

    return {chunk_id: embed_text(content) for chunk_id, content in chunks}


def main() -> None:
    """为缺少向量的手册片段生成并保存向量。

    从 DATABASE_URL 读取连接配置，在单个事务中更新向量。
    事务提交后输出处理数量，出现异常时回滚本次更新。
    """

    parser = argparse.ArgumentParser(description="给手册片段补齐向量")
    parser.add_argument("--doc-id", help="手册标识")
    parser.add_argument("--revision", type=int, help="手册修订号")
    args = parser.parse_args()

    if (args.doc_id is None) != (args.revision is None):
        parser.error("--doc-id 和 --revision 必须一起提供")
    engine = create_engine(os.environ["DATABASE_URL"])
    statement = (
        select(DocumentChunk)
        .where(DocumentChunk.embedding.is_(None))
        .order_by(DocumentChunk.id)
    )

    if args.doc_id is not None:
        statement = (
            statement
            .join_from(
                DocumentChunk,
                DocumentRevision,
                DocumentChunk.document_revision_id == DocumentRevision.id,
            )
            .join(Document, DocumentRevision.document_id == Document.id)
            .where(
                Document.slug == args.doc_id,
                DocumentRevision.revision_number == args.revision,
            )
        )

    with Session(engine) as session:
        with session.begin():
            chunks = chunks = session.scalars(statement).all()

            for chunk in chunks:
                chunk.embedding = embed_text(chunk.content)

    print(f"已补齐 {len(chunks)} 个片段的向量")


if __name__ == "__main__":
    main()