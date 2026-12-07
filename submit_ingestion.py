import os
import sys
from uuid import UUID, uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from models import IngestionJob
from worker import process_ingestion_job

from sqlalchemy.engine import Engine

def submit_ingestion(
    doc_id: str,
    engine: Engine,
    *,
    source_markdown: str | None = None,
) -> UUID:
    """保存排队任务，再用同一个 UUID 投递给 Celery。"""
    job_id = uuid4()

    with Session(engine) as session, session.begin():
        session.add(
            IngestionJob(
                id=job_id,
                doc_id=doc_id,
                status="queued",
                source_markdown=source_markdown,
            )
        )

    process_ingestion_job.apply_async(task_id=str(job_id))
    return job_id


def main() -> None:
    """创建排队记录，并用同一个 UUID 投递 Celery 任务。"""
    if len(sys.argv) != 2:
        raise SystemExit("用法：python submit_ingestion.py 手册标识")

    print("提交入库任务，手册标识******", sys.argv)

    engine = create_engine(os.environ["DATABASE_URL"])

    try:
        job_id = submit_ingestion(sys.argv[1], engine)
    finally:
        engine.dispose()

    print("任务 ID", job_id)


if __name__ == "__main__":
    main()