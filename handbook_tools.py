from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backpack_tools import GearItem
from ingest import parse_handbook
from models import Document, DocumentRevision

gear_items_adapter = TypeAdapter(list[GearItem])


def load_published_requirements(
    slug: str, month: int, engine: Engine
) -> list[GearItem] | None:
    """读取指定手册当前发布版本中适用于该月份的装备要求。"""
    statement = (
        select(DocumentRevision.source_markdown)
        .join(Document, Document.published_revision_id == DocumentRevision.id)
        .where(Document.slug == slug, DocumentRevision.month == month)
    )

    with Session(engine) as session:
        source_markdown = session.execute(statement).scalar_one_or_none()

    if source_markdown is None:
        return None

    metadata, _ = parse_handbook(source_markdown, slug)
    rules = metadata.get("gear_requirements")
    if rules is None:
        return None

    return gear_items_adapter.validate_python(rules, strict=True)