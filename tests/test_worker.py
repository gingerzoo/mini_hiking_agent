import os
from uuid import uuid4

from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from models import IngestionJob
from worker import process_ingestion_job


def test_worker_records_invalid_markdown_as_failed(monkeypatch):
    """手册元数据无效时，worker 将失败状态写入任务表。"""
    test_url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", test_url)

    engine = create_engine(test_url)
    job_id = uuid4()

    try:
        with Session(engine) as session, session.begin():
            session.add(
                IngestionJob(
                    id=job_id,
                    doc_id="test-invalid-handbook",
                    status="queued",
                    source_markdown="# 缺少 YAML 元数据的手册",
                )
            )

        result = process_ingestion_job.apply(task_id=str(job_id), throw=False)
        assert result.failed()

        with Session(engine) as session:
            job = session.get(IngestionJob, job_id)
            assert job is not None
            assert job.status == "failed"
            assert job.error_message == "入库失败（ValueError）"
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(IngestionJob).where(IngestionJob.id == job_id))
        engine.dispose()