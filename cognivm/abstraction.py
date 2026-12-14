"""Closed-vocabulary, consent-bound views. Never copy source text into a public hint."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .privacy import ExposureContext


@dataclass(frozen=True)
class Hint:
    code: str
    domain: str
    text: str
    match: str


HINTS = (
    Hint(
        "less_sugar", "food", "优先提供少糖或无糖选项。", "少糖|无糖|控糖|低糖|不加糖"
    ),
    Hint("less_salt", "food", "优先提供清淡少盐选项。", "少盐|低盐|清淡"),
    Hint(
        "no_peanut",
        "food",
        "排除含花生的选项，并核对配料。",
        "花生过敏|不能吃花生|不含花生",
    ),
    Hint(
        "few_steps",
        "travel",
        "优先推荐步行较少、有电梯的路线。",
        "少走路|避免爬楼|少步行|不爬楼",
    ),
    Hint("quiet", "travel", "优先推荐安静的场所。", "安静的地方|安静的场所|安静的房间"),
    Hint("busy", "schedule", "该时段已有安排，请另选时间。", "预约|面试安排|复查|挂号"),
)


# A view represents *one* instruction. Don't let the order of the vocabulary
# decide between two different proposals, or silently invert a correction.
_BEFORE = re.compile(
    r"(?:不再|不要|不想|不必|不需要|不用|无需|没有|不是|并非|别|取消|撤销|以前|曾经|是否|没对|不打算)"
    r"[^，。！？；,;!?\n]{0,12}$|(?:不|没|非|不对|不吃|拒绝|不喜欢)$"
)
_AFTER = re.compile(
    r"^(?:已经|已|就|也|又|的要求|的安排|[，,]){0,3}"
    r"(?:取消|撤销|作废|过期|结束|不算|不必|不用|不要|不需要|改成|改为|吗|[？?])"
)
_CONTRADICTION = {
    "less_sugar": re.compile(r"全糖|多加糖|正常糖"),
    "less_salt": re.compile(r"重盐|多放盐|多加盐"),
    "busy": re.compile(r"取消|改期|撤销|作废|没约上"),
}


def suggest(text: str, domain: str) -> Hint | None:
    """Propose a single unambiguous code. Never reinterpret a stored grant."""
    candidate = None
    for hint in HINTS:
        if hint.domain != domain:
            continue
        for match in re.finditer(hint.match, text):
            if candidate is not None and candidate != hint:
                return None
            # Check outside the matched span: 不加糖 and 不爬楼 are positive
            # matches in their own right. Keep the original text untouched.
            before = text[max(0, match.start() - 20) : match.start()].rstrip()
            after = text[match.end() :].lstrip()
            if _BEFORE.search(before) or _AFTER.search(after):
                return None
            candidate = hint
    if candidate:
        conflict = _CONTRADICTION.get(candidate.code)
        if conflict and conflict.search(text):
            return None
    return candidate


def disclose(code, context, domain, approved):
    if not approved or ExposureContext(context) != ExposureContext.PUBLIC_SCREEN:
        return None
    return next((h.text for h in HINTS if h.code == code and h.domain == domain), None)
