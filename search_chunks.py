import os

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ingest import embed_text
from models import Document, DocumentChunk, DocumentRevision

import json
from urllib.request import Request, urlopen

import ssl
import truststore

from sqlalchemy.engine import Engine

def generate_answer(question: str, evidence: str) -> str:
    """根据检索资料生成带引用的回答。"""
    messages = [
        {
            "role": "system",
            "content": "只使用与问题场景匹配的资料回答，并引用资料编号。资料不足时说明缺少什么。",
        },
        {
            "role": "user",
            "content": f"资料：\n{evidence}\n\n问题：{question}",
        },
    ]
    return call_deepseek(messages)


def call_deepseek(messages: list[dict[str, str]]) -> str:
    """发送普通文本请求，返回模型回复正文。"""
    message = request_deepseek_message({
        "model": "deepseek-flash",
        "stream": False,
        "messages": messages,
    })
    return message["content"]


def request_deepseek_message(payload: dict) -> dict:
    """发送聊天请求，返回完整的 assistant 消息。"""

    request = Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    tls_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(request, timeout=60, context=tls_context) as response:
        result = json.load(response)

    return result["choices"][0]["message"]

PLACE_HANDBOOKS = {
    "云杉山屋": ("spruce-hut", "松岚"),
    "石桥山屋": ("stonebridge-hut", "竹溪"),
    "溪岸营地": ("brook-camp", "松岚"),
}


def infer_handbook_scope(question: str) -> tuple[str, ...] | None:
    """为明确的单地点设施或装备问题选定手册。"""
    places = [place for place in PLACE_HANDBOOKS if place in question]
    if len(places) != 1:
        return None

    slug, route = PLACE_HANDBOOKS[places[0]]
    if any(name in question and name != route for name in ("松岚", "竹溪")):
        return None

    if any(word in question for word in ("比较", "对比", "区别", "还是")):
        return None

    topics = ("床垫", "睡垫", "内胆", "帐篷", "睡袋", "营位", "插座", "装备", "带什么")
    if any(topic in question for topic in topics):
        return (slug,)

    return None


def retrieve_chunks(
    question: str,
    engine: Engine,
    *,
    use_keywords: bool = True,
    allowed_slugs: tuple[str, ...] | None = None,
) -> list[tuple[str, str]]:
    """返回按检索顺序排列的手册引用和片段正文。"""
    """检索已发布的手册片段，并生成带引用的回答。"""

    query_vector = embed_text(question)
    distance = DocumentChunk.embedding.cosine_distance(query_vector)



    statement = (
        select(
            DocumentChunk.id,
            Document.slug, 
            DocumentChunk.section_id, 
            distance.label("distance"), 
        )
        .join_from(DocumentChunk, DocumentRevision,
                   DocumentChunk.document_revision_id == DocumentRevision.id)
        .join(Document, DocumentRevision.document_id == Document.id)
        .where(DocumentChunk.embedding.is_not(None),
               DocumentRevision.id == Document.published_revision_id,)
        .order_by(distance)
        .limit(3)
    )

    if allowed_slugs is not None:
        statement = statement.where(Document.slug.in_(allowed_slugs))

    known_places = ("云杉山屋", "石桥山屋", "溪岸营地")
    matched_places = [place for place in known_places if use_keywords and place in question]

    with Session(engine) as session:
        candidates = {}

        for place in matched_places:
            for chunk_id, slug, section_id in search_keyword(session, place):
                if allowed_slugs is not None and slug not in allowed_slugs:
                    continue
                print(f"关键词候选 {slug}#{section_id}  命中 {place}")
                candidates.setdefault(chunk_id, (slug, section_id))

        vector_rows = session.execute(statement).all()
        for chunk_id, slug, section_id, score in vector_rows:
            print(f"向量候选 {slug}#{section_id}  距离 {score:.4f}")
            candidates.setdefault(chunk_id, (slug, section_id))

        if not candidates:
            return []

        rows = session.execute(
            select(
                DocumentChunk.id,
                DocumentChunk.content,
                distance.label("distance"),
            ).where(
                DocumentChunk.id.in_(list(candidates)),
                DocumentChunk.embedding.is_not(None),
                DocumentChunk.document_revision_id.in_(
                    select(Document.published_revision_id)
                ),
            )
        ).all()
        
    known_topics = ("床垫", "睡垫", "内胆", "帐篷", "睡袋", "营位", "插座")
    matched_topics = [
        topic for topic in known_topics
        if use_keywords and topic in question
    ]

    ranked = []
    for chunk_id, content, cosine_distance in rows:
        topic_hit = any(topic in content for topic in matched_topics)
        place_hit = not matched_places or any(
            place in content for place in matched_places
        )

        boost = 0.03 if topic_hit and place_hit else 0.0
        rank_score = cosine_distance - boost
        print(f"候选 {candidates[chunk_id][0]}#{candidates[chunk_id][1]}  距离 {cosine_distance:.4f}  提升 {boost:.4f}  排序分 {rank_score:.4f}")
        ranked.append((rank_score, chunk_id, content))

    ranked.sort(key=lambda item: (item[0], item[1]))

    results = []
    for rank_score, chunk_id, content in ranked[:3]:
        slug, section_id = candidates[chunk_id]
        citation = f"{slug}#{section_id}"
        print(f"最终采用 {citation}  排序分 {rank_score:.4f}")
        results.append((citation, content))

    return results



def answer_question(question: str, engine: Engine) -> str:
    """检索手册片段，并生成带引用的回答。"""
    allowed_slugs = infer_handbook_scope(question)
    print("检索范围", allowed_slugs)

    chunks = retrieve_chunks(
        question,
        engine,
        use_keywords=allowed_slugs is None,
        allowed_slugs=allowed_slugs,
    )
    if not chunks:
        return "没有检索到可用的手册片段。"

    evidence = "\n\n".join(f"[{citation}]\n{content}" for citation, content in chunks)
    return generate_answer(question, evidence)

def search_keyword(session: Session, keyword: str):
    """按字面关键词查找已发布手册的片段。"""
    keyword = keyword.strip()
    if not keyword:
        return []

    statement = (
        select(
            DocumentChunk.id,
            Document.slug,
            DocumentChunk.section_id,
        )
        .join_from(
            DocumentChunk,
            DocumentRevision,
            DocumentChunk.document_revision_id == DocumentRevision.id,
        )
        .join(Document, DocumentRevision.document_id == Document.id)
        .where(
            DocumentRevision.id == Document.published_revision_id,
            DocumentChunk.content.contains(keyword, autoescape=True),
        )
        .order_by(DocumentChunk.id)
    )

    return session.execute(statement).all()

def main() -> None:
    """从终端读取问题并显示回答。"""
    question = input("请输入问题：").strip()
    if not question:
        raise SystemExit("请输入一个问题")

    engine = create_engine(os.environ["DATABASE_URL"])
    answer = answer_question(question, engine)
    print(f"\n回答：\n{answer}")

if __name__ == "__main__":
    main()