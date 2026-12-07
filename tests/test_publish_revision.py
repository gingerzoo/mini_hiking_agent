import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from models import Document, DocumentChunk, DocumentRevision
from publish_revision import publish_revision

import pytest


@pytest.mark.parametrize(
    "v2_has_embedding",
    [
        pytest.param(False, id="missing-embedding"),
        pytest.param(True, id="complete-embedding"),
    ],
)
def test_publish_revision(v2_has_embedding: bool):
    """验证新版发布需要完整向量，并且发布指针只能向前切换。"""
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    vector = [1.0] + [0.0] * 1023

    with Session(engine) as session:
        handbook = Document(slug="test-hut")
        session.add(handbook)
        session.flush()

        v1 = DocumentRevision(
            document_id=handbook.id,
            revision_number=1,
            month=10,
            source_markdown="第 1 版住宿说明",
        )
        v2 = DocumentRevision(
            document_id=handbook.id,
            revision_number=2,
            month=10,
            source_markdown="第 2 版住宿说明",
        )
        session.add_all([v1, v2])
        session.flush()

        session.add_all([
            DocumentChunk(
                document_revision_id=v1.id,
                section_id="bedding",
                chunk_index=0,
                content="第 1 版住宿说明",
                embedding=vector,
            ),
            DocumentChunk(
                document_revision_id=v2.id,
                section_id="bedding",
                chunk_index=0,
                content="第 2 版住宿说明",
                embedding=vector if v2_has_embedding else None,
            ),
        ])
        session.flush()

        assert publish_revision(session, handbook.slug, 1) is True
        assert publish_revision(session, handbook.slug, 2) is v2_has_embedding

        assert publish_revision(session, handbook.slug, 1) is False

        session.refresh(handbook)
        expected_id = v2.id if v2_has_embedding else v1.id
        assert handbook.published_revision_id == expected_id