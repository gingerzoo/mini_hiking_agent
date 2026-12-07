from sqlalchemy import text
from sqlalchemy.orm import Session


def publish_revision(session: Session, doc_id: str, revision_number: int) -> bool:
    """发布向量齐全的较新修订，返回发布指针是否已更新。"""
    statement = text("""
        UPDATE documents AS d
        SET published_revision_id = r.id
        FROM document_revisions AS r
        WHERE d.slug = :doc_id
          AND r.document_id = d.id
          AND r.revision_number = :revision_number
          AND EXISTS (
              SELECT 1 FROM document_chunks AS c
              WHERE c.document_revision_id = r.id
          )
          AND NOT EXISTS (
              SELECT 1 FROM document_chunks AS c
              WHERE c.document_revision_id = r.id
                AND c.embedding IS NULL
          )
          AND (
              d.published_revision_id IS NULL
              OR EXISTS (
                  SELECT 1 FROM document_revisions AS current_revision
                  WHERE current_revision.id = d.published_revision_id
                    AND current_revision.revision_number < r.revision_number
              )
          )
        RETURNING r.id
    """)

    published_id = session.scalar(
        statement,
        {"doc_id": doc_id, "revision_number": revision_number},
    )
    return published_id is not None