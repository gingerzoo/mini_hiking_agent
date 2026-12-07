import os
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from models import Document, DocumentChunk, DocumentRevision
from pathlib import Path
import yaml
import re
import json
from urllib.request import Request, urlopen


def parse_handbook(source_markdown: str, source_name: str = "手册"):
    """从 Markdown 原文中提取 YAML 元数据和正文。"""
    lines = source_markdown.splitlines(keepends=True)

    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{source_name} 缺少元数据起始标记")

    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            metadata = yaml.safe_load("".join(lines[1:index]))
            if not isinstance(metadata, dict):
                raise ValueError(f"{source_name} 的元数据必须是键值对")

            body = "".join(lines[index + 1:]).lstrip("\n")
            return metadata, body

    raise ValueError(f"{source_name} 缺少元数据结束标记")


def read_handbook(path: Path):
    """读取手册文件，返回完整原文、元数据和正文。"""
    source_markdown = path.read_text(encoding="utf-8")
    metadata, body = parse_handbook(source_markdown, str(path))
    return source_markdown, metadata, body

def split_sections(body: str) -> list[dict]:
    """按 HTML 锚点将手册正文切成章节片段。

    Args:
        body: 已移除 YAML 元数据的 Markdown 正文。

    Returns:
        按原文顺序排列的片段字典。每个字典包含 section_id、
        chunk_index 和 content。当前每章生成一块，编号为 0。

    Raises:
        ValueError: 正文没有可识别的章节锚点。
    """
    parts = re.split(r'^<a id="([^"]+)"></a>[ \t]*$', body, flags=re.MULTILINE)

    if len(parts) == 1:
        raise ValueError("手册正文缺少章节锚点")

    chunks = []
    for index in range(1, len(parts), 2):
        section_id = parts[index]
        content = parts[index + 1].strip()
        chunks.append({
            "section_id": section_id,
            "chunk_index": 0,
            "content": content,
        })

    return chunks

def embed_text(text: str) -> list[float]:
    """调用本机 Ollama 的 BGE-M3 模型生成文本向量。

    Args:
        text: 待向量化的手册片段或用户问题。

    Returns:
        按模型输出顺序排列的 1024 个浮点数。

    Raises:
        urllib.error.URLError: 无法连接服务，或服务返回 HTTP 错误。
        TimeoutError: 等待服务响应超时。
        json.JSONDecodeError: 服务响应无法解析为 JSON。
        ValueError: 返回向量的维度与 1024 不符。
    """
    payload = json.dumps({"model": "bge-m3", "input": text}).encode("utf-8")
    request = Request(
        os.environ.get("EMBEDDING_URL", "http://127.0.0.1:11434/api/embed"),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=60) as response:
        vector = json.load(response)["embeddings"][0]

    if len(vector) != 1024:
        raise ValueError(f"预期 1024 维，实际得到 {len(vector)} 维")

    return vector

def store_handbook_text(
    session: Session,
    source_markdown: str,
    *,
    source_name: str = "手册",
    expected_doc_id: str | None = None,
) -> bool:
    """导入 Markdown 原文。新增修订返回 True，相同修订已存在返回 False。"""
    metadata, body = parse_handbook(source_markdown, source_name)

    if expected_doc_id is not None and metadata["doc_id"] != expected_doc_id:
        raise ValueError("手册原文的 doc_id 与入库任务不一致")

    chunks = split_sections(body)

    document = session.execute(
        select(Document).where(Document.slug == metadata["doc_id"])
    ).scalar_one_or_none()

    if document is None:
        document = Document(slug=metadata["doc_id"])
        session.add(document)
        session.flush()

    existing_revision = session.execute(
        select(DocumentRevision).where(
            DocumentRevision.document_id == document.id,
            DocumentRevision.revision_number == metadata["revision"],
        )
    ).scalar_one_or_none()

    if existing_revision is not None:
        if existing_revision.source_markdown != source_markdown:
            raise ValueError("同一修订号已有不同的原文，请提高手册的 revision")
        return False

    revision = DocumentRevision(
        document_id=document.id,
        revision_number=metadata["revision"],
        month=metadata["month"],
        source_markdown=source_markdown,
    )
    session.add(revision)
    session.flush()
    print("修订记录 ID =", revision.id)

    for chunk in chunks:
        session.add(DocumentChunk(document_revision_id=revision.id, **chunk))

    return True

def store_handbook(session: Session, path: Path) -> bool:
    """读取本地手册文件，并复用文本入库逻辑。"""
    return store_handbook_text(
        session,
        path.read_text(encoding="utf-8"),
        source_name=str(path),
    )


if __name__ == "__main__":
    path = Path("data/knowledge/spruce-hut.md")
    print("database url:", os.environ["DATABASE_URL"])
    engine = create_engine(os.environ["DATABASE_URL"])

    with Session(engine) as session:
        for path in sorted(Path("data/knowledge").glob("*.md")):
            with session.begin():
                inserted = store_handbook(session, path)

            status = "已入库" if inserted else "相同修订已存在，跳过"
            print(f"{path.name}：{status}")

    print("手册已入库" if inserted else "相同修订已存在，跳过")
