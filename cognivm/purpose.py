"""Conservative Chinese task matching *after* scope, version and consent checks.

Authorizing a recommendation is not a request to use it on every turn. Match
the decision being made, not just the topic or words from the recommendation.
These functions neither read the ledger nor cache personal text.
"""

from __future__ import annotations

import re

from .abstraction import HINTS

_DOMAIN = {h.code: h.domain for h in HINTS}

# Both sides of a match use the same vocabulary. A source describes a topic;
# a request additionally needs an action, or an explicit short slot lookup.
_TOPIC = {
    "less_sugar": re.compile(
        r"喝|饮料|饮品|[奶果红绿热冷]?茶|咖啡|美式|奶昔|拿铁|牛奶|果汁|汽水|可乐|"
        r"甜度|甜味|[少无低全]?糖|分甜"
    ),
    "less_salt": re.compile(
        r"[少低]?盐|咸|清淡|口味|调味|钠|[早午晚][餐饭]|吃饭|点菜|吃什么"
    ),
    "no_peanut": re.compile(r"花生|过敏|忌口|配料|坚果|零食|点心|糕点|不能吃"),
    "few_steps": re.compile(
        r"路线|线路|交通|换乘|步行|走路|怎么走|楼梯|电梯|爬楼|坐车|地铁|公交"
    ),
    "quiet": re.compile(r"住宿|住在|入住|住哪|旅馆|宾馆|酒店|民宿|订房|房间|客房|安静"),
    "busy": re.compile(
        r"日程|预约|约会|复查|挂号|面试|安排|排期|开会|会议|时间|时段|有空|空[档闲]|冲突|见面"
    ),
}
_DRINK = re.compile(r"咖啡|美式|拿铁|茶|奶昔|牛奶|果汁|汽水|可乐")


def _drinks(text: str) -> set[str]:
    return {
        "咖啡" if name in {"美式", "拿铁"} else name
        for name in _DRINK.findall(text)
    }


_NOT_PERSONAL = re.compile(
    r"发票|报销|付款|价格|多少钱|费用|优惠|停车|营业|打烊|开门|关门|物流|运费|退款|"
    r"翻译|英文|英语|定义|什么意思|解释|科普|新闻|历史|起源|统计|包装|广告|"
    r"下载|导出|分享|配色|换算|设置|日历格式|"
    r"咖啡[机具杯店]|茶[具壶杯馆店]|餐具|会议室|议程|软件|商标|"
    r"已(?:经)?安排|(?:安排|选|挑|决定)(?:好|完|了)|"
    r"(?<!其)[他她]|别人|同事|朋友|家人|孩子|父母|爸爸|妈妈|客户|"
    r"不要(?:用|参考)|别(?:用|参考)|忽略(?:我|偏好|记忆)"
)
_CHOOSE = re.compile(
    r"选|挑|推荐|建议|适合我|合适|还是|该不该|怎么点|吃什么|喝什么|喝啥"
)
_ACTION = {
    "less_sugar": re.compile(r"加不加|放不放|加多少|几分甜|要多甜"),
    "less_salt": re.compile(r"放多少|加多少|怎么放|怎么调|怎么做|比较"),
    "no_peanut": re.compile(r"核对|检查|留意|注意|避开|不能吃|能吃吗|过敏风险"),
    "few_steps": re.compile(r"怎么走|怎么去|如何去|走哪|规划|怎么换乘"),
    "busy": re.compile(
        r"怎么排|排在|帮我安排|怎么安排|有.{0,4}安排吗|改期|冲突|有空|空档|空闲|"
        r"能.{0,4}约|哪天|几点|什么时候|(?:选|找|挑).{0,8}(?:时间|时段|日期)"
    ),
}


def _task(query: str, domain: str) -> str | None:
    q = "".join(query.split()).strip("，,。.!！?？")
    if len(q) < 2 or _NOT_PERSONAL.search(q):
        return None
    matches = []
    for code, topic in _TOPIC.items():
        if domain != _DOMAIN[code] or not topic.search(q):
            continue
        action = _ACTION.get(code)
        choice = code != "busy" and _CHOOSE.search(q)
        if topic.fullmatch(q) or choice or (action and action.search(q)):
            matches.append(code)
    # A hotel can be the destination of a route rather than a choice of room.
    if "few_steps" in matches and re.search(r"怎么走|怎么去|如何去|换乘", q):
        return "few_steps"
    return matches[0] if len(matches) == 1 else None


def applicable(code: str, query: str, domain: str) -> bool:
    """Only a recognized decision can activate its corresponding saved code."""
    return code in _DOMAIN and _task(query, domain) == code


def raw_applicable(text: str, query: str, domain: str, overlap: float) -> bool:
    """Filter otherwise permitted source text, never turn it into a grant."""
    if domain == "general":
        return overlap > 0
    if domain == "food" and query.strip() == "推荐":
        # An open recommendation can use an explicit preference, not a fact.
        return bool(re.search(r"喜欢|习惯|偏好|爱吃|爱喝", text))
    task = _task(query, domain)
    if task == "less_sugar" and (focus := _drinks(query)):
        # An item-specific request excludes preferences for unrelated items;
        # a general sugar rule that names no drink can still apply.
        other = _drinks(text)
        if other and focus.isdisjoint(other):
            return False
    return task is not None and _TOPIC[task].search(text) is not None
