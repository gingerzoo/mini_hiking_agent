from celery import Celery
import os
import re
from pathlib import Path

from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from ingest import store_handbook, store_handbook_text

from models import IngestionJob

from uuid import UUID

from urllib.error import HTTPError, URLError

from backfill_embeddings import prepare_revision_embeddings
from ingest import parse_handbook, store_handbook, store_handbook_text
from models import DocumentChunk, IngestionJob
from publish_revision import publish_revision

celery_app = Celery(
    "hiking",
    broker="redis://127.0.0.1:6379/0",
)


@celery_app.task
def echo_task(message: str) -> str:
    """返回收到的消息，供验证 Redis 投递和 worker 执行。"""
    return f"worker 收到：{message}"

@celery_app.task
def ingest_handbook_task(doc_id: str) -> str:
    """根据手册标识，在独立事务中导入手册和章节片段。"""
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", doc_id) is None:
        raise ValueError("手册标识只能由小写字母、数字和连接号组成")

    knowledge_dir = Path(__file__).resolve().parent / "data" / "knowledge"
    path = knowledge_dir / f"{doc_id}.md"
    engine = create_engine(os.environ["DATABASE_URL"])

    try:
        with Session(engine) as session, session.begin():
            inserted = store_handbook(session, path)
    finally:
        engine.dispose()

    return "已入库" if inserted else "相同修订已存在，跳过"

@celery_app.task(bind=True, max_retries=2)
def process_ingestion_job(self) -> str:
    """按 Celery 任务 ID 查找入库记录，并更新处理状态。"""
    print(f"worker 领取任务 {self} 处理入库")
    job_id = UUID(self.request.id)
    engine = create_engine(os.environ["DATABASE_URL"])

    try:
        with Session(engine) as session, session.begin():
            doc_id = session.scalar(
                update(IngestionJob)
                .where(IngestionJob.id == job_id, IngestionJob.status == "queued")
                .values(status="running")
                .returning(IngestionJob.doc_id)
            )

        if doc_id is None:
            return "没有可领取的排队任务"

        try:
            if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", doc_id) is None:
                raise ValueError("手册标识格式无效")

            path = Path(__file__).resolve().parent / "data" / "knowledge" / f"{doc_id}.md"

            # 第一段：保存原文和片段，记下本次提交的是第几版。
            with Session(engine) as session, session.begin():
                job = session.get(IngestionJob, job_id)
                source_markdown = job.source_markdown
                if source_markdown is None:
                    source_markdown = path.read_text(encoding="utf-8")

                metadata, _ = parse_handbook(source_markdown, doc_id)
                revision_number = metadata["revision"]
                inserted = store_handbook_text(
                    session,
                    source_markdown,
                    source_name=doc_id,
                    expected_doc_id=doc_id,
                )

            # 第二段：生成向量。
            embeddings = prepare_revision_embeddings(engine, doc_id, revision_number)
        

            # 第三段：写向量、尝试发布、记录任务成功。
            with Session(engine) as session, session.begin():
                for chunk_id, vector in embeddings.items():
                    session.execute(
                        update(DocumentChunk)
                        .where(
                            DocumentChunk.id == chunk_id,
                            DocumentChunk.embedding.is_(None),
                        )
                        .values(embedding=vector)
                    )

                published = publish_revision(session, doc_id, revision_number)
                job = session.get(IngestionJob, job_id)
                job.status = "succeeded"
                job.error_message = None


        except Exception as exc:
            if isinstance(exc, HTTPError):
                retryable = exc.code == 429 or 500 <= exc.code < 600
            else:
                retryable = isinstance(exc, (URLError, TimeoutError))

            should_retry = retryable and self.request.retries < self.max_retries

            with Session(engine) as session, session.begin():
                job = session.get(IngestionJob, job_id)
                job.status = "queued" if should_retry else "failed"
                job.error_message = f"入库失败（{type(exc).__name__}）"

            if should_retry:
                raise self.retry(exc=exc, countdown=5)

            raise

        return f"新增修订={inserted}，生成向量={len(embeddings)}，发布指针已更新={published}"
    finally:
        engine.dispose()