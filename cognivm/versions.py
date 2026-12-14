"""Conservative versioning of explicit, single-slot changes."""

from __future__ import annotations

import re

_SLOTS = {
    "sweetness": "少糖|低糖|无糖|全糖|多加糖|正常糖|不加糖|控糖|半糖|甜度",
    "salt": "低盐|少盐|清淡|重盐|多放盐",
    "coffee": "咖啡|美式|拿铁|coffee|espresso|latte",
    "residence": "搬到|定居|居住在|我住在|live in|moved to",
    "workstation": "主力开发机|主力电脑|开发环境改",
    "diet": "纯素|吃素|素食|vegetarian|vegan",
}
_CHANGE = re.compile(
    "不再|改口|改成|改为|改喝|改用|更正|搬到|定居|刚换了|全面转向|现在开始|以后都|"
    "不需要再|不要再|moved to|switched to|no longer|now use",
    re.I,
)


def slot_for(text: str) -> str | None:
    if re.search("[?？]|如果|假如|例如|假设|同事|朋友|家人|他喜欢|她喜欢", text):
        return None
    hits = [k for k, pattern in _SLOTS.items() if re.search(pattern, text, re.I)]
    return hits[0] if len(hits) == 1 else None


def is_change(text: str) -> bool:
    return bool(_CHANGE.search(text))


def register(conn, event_id, scope, text, tags):
    """Under the confirmation lock. A lease never retires the base."""
    slot = slot_for(text)
    if not slot or "view" in tags:
        return
    key = scope.entity_id, scope.modality.value, scope.domain, slot
    temporary = "temporary" in tags
    if not temporary and (is_change(text) or "restore" in tags):
        conn.execute(
            """
            UPDATE memory_versions SET retired=1
            WHERE entity=? AND mode=? AND domain=? AND slot=? AND retired=0
        """,
            key,
        )
    conn.execute(
        """
        INSERT INTO memory_versions(event_id, entity, mode, domain, slot, temporary)
        VALUES(?,?,?,?,?,?)
    """,
        (event_id, *key, int(temporary)),
    )
