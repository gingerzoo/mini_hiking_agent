from backpack_tools import GearItem


def compare_gear(
    backpack: list[GearItem],
    requirements: list[GearItem],
) -> dict[str, list[str]]:
    """对照装备要求，将物品编号分为已具备、需补充和待确认。"""
    inventory = {item["item_id"]: item for item in backpack}
    result: dict[str, list[str]] = {"have": [], "need": [], "unknown": []}

    for requirement in requirements:
        item_id = requirement["item_id"]
        item = inventory.get(item_id)

        if item is None or item["quantity"] < requirement["quantity"]:
            result["need"].append(item_id)
            continue

        checks = [
            (item["attributes"].get(key), expected)
            for key, expected in requirement["attributes"].items()
        ]

        if any(actual is not None and actual != expected for actual, expected in checks):
            result["need"].append(item_id)
        elif any(actual is None for actual, _ in checks):
            result["unknown"].append(item_id)
        else:
            result["have"].append(item_id)

    return result