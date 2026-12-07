from fastapi import FastAPI

import os

from fastapi import FastAPI, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

from search_chunks import answer_question

from uuid import UUID

from sqlalchemy.orm import Session

from models import IngestionJob

from submit_ingestion import submit_ingestion

import yaml 
from ingest import parse_handbook

from trip_graph import trip_graph

app = FastAPI()


engine = create_engine(os.environ["DATABASE_URL"])

class AskRequest(BaseModel):
    question: str

class IngestionRequest(BaseModel):
    doc_id: str = Field(
        max_length=100,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )

class TripRequest(BaseModel):
    question: str | None = None
    user_id: str = Field(min_length=1)
    selected_location_id: int | None = Field(default=None, gt=0)
    thread_id: UUID



@app.get("/health")
def health():
    """返回服务的健康检查结果。

    Returns:
        包含 status 字段的字典，用于确认 FastAPI 能处理请求。
    """
    return {"status": "ok"}

@app.post("/ask")
def ask(payload: AskRequest) -> dict[str, str]:
    """接收一个问题并返回手册问答结果。"""
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="请输入一个问题")

    return {"answer": answer_question(question, engine)}

@app.post("/trip")
def plan_trip(payload: TripRequest) -> dict[str, object]:
    """处理一轮徒步问答或装备规划。"""
    question = (payload.question or "").strip()
    selected_id = payload.selected_location_id

    if bool(question) == (selected_id is not None):
        raise HTTPException(status_code=422, detail="请提交一个问题或一个地点 ID")

    graph_input = {
        "question": question,
        "selected_location_id": selected_id,
    }

    result = trip_graph.invoke(
        graph_input,
        config={
            "configurable": {
                "thread_id": f"{payload.user_id}:{payload.thread_id}",
            },
        },
        context={"engine": engine, "user_id": payload.user_id},
    )

    location_options = []

    if result["intent"] == "weather":
        for place in result.get("pending_weather_locations", []):
            label = " · ".join(
                place[key]
                for key in ("name", "admin2", "admin1", "country")
                if place.get(key)
            )
            location_options.append({
                "id": place["id"],
                "label": label,
            })

    return {
        "thread_id": str(payload.thread_id),
        "intent": result["intent"],
        "answer": result["response"],
        "gear_result": result.get("gear_result"),
        "location_options": location_options,
    }

@app.get("/ingestion-jobs/{job_id}")
def get_ingestion_job(job_id: UUID) -> dict[str, str | None]:
    """按任务 ID 查询手册入库状态。"""
    with Session(engine) as session:
        job = session.get(IngestionJob, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="入库任务不存在")

        return {
            "id": str(job.id),
            "doc_id": job.doc_id,
            "status": job.status,
            "error_message": job.error_message,
        }

@app.post("/ingestion-jobs", status_code=202)
def create_ingestion_job(payload: IngestionRequest) -> dict[str, str]:
    """提交手册入库任务，并返回任务编号和查询路径。"""
    job_id = submit_ingestion(payload.doc_id, engine)

    return {
        "id": str(job_id),
        "status_url": f"/ingestion-jobs/{job_id}",
    }

@app.post("/ingestion-jobs/upload", status_code=202)
def upload_handbook(file: UploadFile) -> dict[str, str]:
    """读取上传的 Markdown，并提交异步入库任务。"""
    try:
        source_markdown = file.file.read().decode("utf-8")
        metadata, _ = parse_handbook(source_markdown)
        payload = IngestionRequest(doc_id=metadata.get("doc_id"))
    except (ValueError, yaml.YAMLError) as exc:
        raise HTTPException(
            status_code=422,
            detail="请上传 UTF-8 Markdown，并在 YAML 元数据中填写有效的 doc_id",
        ) from exc

    job_id = submit_ingestion(
        payload.doc_id,
        engine,
        source_markdown=source_markdown,
    )
    return {
        "id": str(job_id),
        "status_url": f"/ingestion-jobs/{job_id}",
    }