import os
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from models import IngestionJob


def test_get_ingestion_job_returns_status_and_404(monkeypatch):
    """已登记任务返回状态，未知任务返回 404。"""
    test_url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", test_url)

    import main

    engine = create_engine(test_url)
    monkeypatch.setattr(main, "engine", engine)
    job_id = uuid4()

    try:
        with Session(engine) as session, session.begin():
            session.add(
                IngestionJob(
                    id=job_id,
                    doc_id="test-api-handbook",
                    status="failed",
                    error_message="入库失败（ValueError）",
                )
            )

        with TestClient(main.app) as client:
            response = client.get(f"/ingestion-jobs/{job_id}")
            assert response.status_code == 200
            assert response.json() == {
                "id": str(job_id),
                "doc_id": "test-api-handbook",
                "status": "failed",
                "error_message": "入库失败（ValueError）",
            }

            missing = client.get(f"/ingestion-jobs/{uuid4()}")
            assert missing.status_code == 404
            assert missing.json() == {"detail": "入库任务不存在"}
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(IngestionJob).where(IngestionJob.id == job_id))
        engine.dispose()