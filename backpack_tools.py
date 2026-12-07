from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from typing import TypedDict

from models import Backpack, BackpackItem

class GearItem(TypedDict):
    item_id: str
    quantity: int
    attributes: dict[str, object]


def get_backpack(user_id: str, engine: Engine) -> list[GearItem] | None:
    """读取用户背包。没有背包记录时返回 None。"""
    with Session(engine) as session:
        backpack_id = session.scalars(
            select(Backpack.id).where(Backpack.user_id == user_id)
        ).one_or_none()

        if backpack_id is None:
            return None

        items = session.scalars(
            select(BackpackItem)
            .where(BackpackItem.backpack_id == backpack_id)
            .order_by(BackpackItem.item_id)
        ).all()

        return [
            {
                "item_id": item.item_id,
                "quantity": item.quantity,
                "attributes": item.attributes,
            }
            for item in items
        ]