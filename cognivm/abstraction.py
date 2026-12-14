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


def suggest(text, domain):
    """A proposal needs an explicit user preview and grant before use."""
    return next(
        (h for h in HINTS if h.domain == domain and re.search(h.match, text)), None
    )


def disclose(code, context, domain, approved):
    if not approved or ExposureContext(context) != ExposureContext.PUBLIC_SCREEN:
        return None
    return next((h.text for h in HINTS if h.code == code and h.domain == domain), None)
