import os

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ingest import store_handbook_text
from models import Document, DocumentChunk, DocumentRevision


def test_same_markdown_is_imported_only_once():
    """重复导入相同 Markdown 时复用已有修订和片段。"""
    markdown = """---
doc_id: test-repeat-hut
route_id: songlan
month: 10
revision: 1
---

# 测试山屋

<a id="bedding"></a>

## 住宿装备

住客须自带一条可拆洗睡袋内胆。
"""

    engine = create_engine(os.environ["TEST_DATABASE_URL"])

    with Session(engine) as session:
        assert store_handbook_text(session, markdown) is True
        assert store_handbook_text(session, markdown) is False

        handbook = session.scalars(
            select(Document).where(Document.slug == "test-repeat-hut")
        ).one()

        revisions = session.scalars(
            select(DocumentRevision).where(
                DocumentRevision.document_id == handbook.id
            )
        ).all()
        assert len(revisions) == 1

        chunks = session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.document_revision_id == revisions[0].id
            )
        ).all()
        assert len(chunks) == 1
        assert chunks[0].section_id == "bedding"