"""Conservative Chinese task matching *after* scope, version and consent checks.

Authorizing a recommendation is not a request to use it on every turn. Match
the decision being made, not just the topic or words from the recommendation.
These functions neither read the ledger nor cache personal text.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .abstraction import HINTS

_DOMAIN = {h.code: h.domain for h in HINTS}

# Both sides share the same source vocabulary. A request can also describe a
# decision *without* naming a stored attribute. Never add these extra cues to
# source matching: a time expression in a diary is not a scheduling policy.
_TOPIC = {
    "less_sugar": re.compile(
        r"喝|饮料|饮品|[奶果红绿热冷]?茶|咖啡|美式|奶昔|拿铁|牛奶|果汁|汽水|可乐|"
        r"甜度|甜味|[少无低全]?糖|分甜"
    ),
    "less_salt": re.compile(
        r"[少低]?盐|咸|清淡|口味|调味|钠|[早午晚][餐饭]|吃饭|点菜|吃什么"
    ),
    "no_peanut": re.compile(
        r"花生|过敏|忌口|配料|坚果|零食|点心|糕点|不能吃|成分表|致敏"
    ),
    "few_steps": re.compile(
        r"路线|线路|交通|换乘|步行|走路|怎么走|楼梯|电梯|爬楼|坐车|地铁|公交"
    ),
    "quiet": re.compile(
        r"住宿|住在|入住|住哪|旅馆|宾馆|酒店|民宿|订房|房间|客房|安静|留宿|过夜|房型|旅舍"
    ),
    "busy": re.compile(
        r"日程|预约|约会|复查|挂号|面试|安排|排期|开会|会议|时间|时段|有空|空[档闲]|冲突|见面"
    ),
}
_DRINK = re.compile(r"咖啡|美式|拿铁|茶|奶昔|牛奶|果汁|汽水|可乐")


def _drinks(text: str) -> set[str]:
    return {
        "咖啡" if name in {"美式", "拿铁"} else name for name in _DRINK.findall(text)
    }


_NOT_PERSONAL = re.compile(
    r"发票|报销|付款|价格|多少钱|费用|优惠|停车|营业|打烊|开门|关门|物流|运费|退款|"
    r"翻译|英文|英语|定义|什么意思|解释|科普|新闻|历史|起源|统计|包装|广告|"
    r"台词|小说|主角|对白|问卷|改写|语法|假设|虚构|文案|口号|一本|写一篇|示例|"
    r"下载|导出|分享|配色|换算|设置|日历格式|"
    r"(?:咖啡|茶|饮品|饮料)(?:叶|滤|专用)?[机纸具壶杯馆店罐盒]|餐具|会议室|议程|软件|商标|"
    r"器具|[瓶壶罐]盖|维修|保养|排队|排序|流程|手续|产地|生产|批次|保质期|"
    r"已(?:经)?安排|(?:安排|选|挑|决定)(?:好|完|了|的)|"
    r"(?<!其)[他她]|别人|同事|朋友|家人|孩子|父母|爸爸|妈妈|客户|邻居|同学|领导|客人|"
    r"(?:不(?:要|必|用|需)?|别|无需|不用)(?:使用|参考|用|考虑|照顾|根据|结合|采纳)|"
    r"忽略(?:我|偏好|记忆)|不按(?:我|个人|偏好)|(?:不(?:是|用)?要?|无需|别)(?:推荐|帮我选|建议)"
)
# A record *about* a meal, a container *for* it and the meal itself have
# different heads. Abstain if a non-personal object or operation competes for
# the request. This applies before both direct and implicit classification.
_REPRESENTATION = re.compile(
    r"翻[成为译]|语言|[记登]录|记载|证明|说明|设计|格式|"
    r"表格|模板|图[片标示形表]|照片|海报|地图|资料|清单|账单|字幕|论文|"
    r"标[签识题注志]|排版|版[式面权]|字[号体]|颜色|尺寸|"
    r"打印|复[印制]|截图|拍照|截屏|转发|绘制|(?:做|画|生成).{0,4}图|"
    r"文件|页面|按钮|表单|软件|密码|客服|申请|押金|单价|折扣|账[户号]"
)
_NON_CONSUMPTION = re.compile(
    r"(?:装|盛|放|收|存|运送|运输|携带)[^，。？！]{1,8}的[^，。？！]{1,6}|"
    r"(?:用来|拿来|用以|用于|专门用).{0,8}[装盛放收存]|"
    r"存放|存储|保存|储藏|过期|收纳|仓储|放[入进在到]|"
    r"[瓶盒袋杯壶罐碗箱纸筒柜](?:子|盖|套|底|身|架|体|哪|该|多|怎么|[，。？！]|$)"
)
_CHOOSE = re.compile(
    r"选|挑|推荐|建议|适合我|合适|还是|该不该|怎么点|吃什么|喝什么|喝啥"
)
_ACTION = {
    "less_sugar": re.compile(r"加不加|放不放|加多少|几分甜|要多甜"),
    "less_salt": re.compile(r"放多少|加多少|怎么放|怎么调|怎么做|比较"),
    "no_peanut": re.compile(
        r"核对|检查|留意|注意|避开|不能吃|能吃吗|过敏风险|能不能吃|可以吃吗|"
        r"能碰吗|能买[吗嘛]|避雷|看看|看下|核实|筛[掉查]|排除|要避|有没有"
    ),
    "few_steps": re.compile(r"怎么走|怎么去|如何去|走哪|规划|怎么换乘"),
    "quiet": re.compile(r"住哪|哪[一几]?[家间层边]|怎么订|如何订|哪个房|睡得|哪种房"),
    "busy": re.compile(
        r"怎么排|排在|帮我安排|怎么安排|有.{0,4}安排吗|改期|冲突|有空|空档|空闲|"
        r"能.{0,4}约|哪天|几点|什么时候|(?:选|找|挑).{0,8}(?:时间|时段|日期)"
    ),
}


# Infer an action–object pair, not a specific food, transport service or
# calendar event. The same question word or suffix alone is not enough.
_QUESTION = re.compile(
    r"如何|怎样|怎么|要不要|需不需要|能否|可否|该不该|是不是|可不可以|哪[个种样档边一条]|"
    r"应不应该|要多|该多|该放|该加|该点|得[加放]|[吗嘛呢]$"
)
_COMPOSE = re.compile(
    r"(?:做|制|调|泡|冲|熬|榨|兑|喝|杯)[\u4e00-\u9fff]{1,7}(?:水|露|浆|汁|饮|奶|[梅豆]汤)"
)
_RECIPE = re.compile(r"[加放减搁掺添兑撒]|配比|原味|浓度")
_TASTE = re.compile(r"[咸淡]度|口味|调味|咸淡|盐|酱料|佐料|调料|味道")
_ORDER = re.compile(r"说|写|告诉|备注|叮嘱|嘱咐|要求|交代|点|选|调|填|注明|描述")
_INGEST = re.compile(r"吃|食|喝|饮|菜|餐|点心|零嘴|入口|忌口|嘴|包装袋")
_INGREDIENTS = re.compile(
    r"原料|成分|配料|用料|致敏|过敏|禁忌|避开|忌口|能[吃喝]|能不能[吃喝]"
)
_INSPECT = re.compile(
    r"留意|注意|查|避开|核|看|确认|筛|排除|过目|有没有|哪些|能否|能不能|安全吗"
)
_VEHICLE = re.compile(
    r"(?:搭|坐|乘|骑|驾|开)[\u4e00-\u9fff]{0,4}(?:车|机|轮|船|艇|铁|巴|渡|交通)"
)
_JOURNEY = re.compile(
    r"去|到|从|往|出发|前往|上山|下山|赶路|抵达|乘|步行|徒步|骑|爬|绕|转乘"
)
_DIRECTION = re.compile(
    r"怎么走|怎么去|如何去|如何走|哪条路|走哪|怎么到|怎么坐|怎么换乘|哪.{0,4}换乘"
)
_LODGING = re.compile(
    r"(?:住|睡|过|歇|留|待)[一二三四五六七八九十两几半个上下\d]{0,4}(?:晚|夜)|住宿|订房|住店"
)
_ROOM = re.compile(r"住哪|睡哪|哪.{0,3}房|床|楼|层|窗|街|隔音|吵|安静|闹|休息")
_WHEN = re.compile(
    r"(?:[今明昨前后每]天|[早午晚]上|[今明][早晚]|[上下]午|中午|傍晚|白天|周末|"
    r"(?:下+|这|本|上|每)(?:个)?(?:周|星期|礼拜|月)|(?:星期|周|礼拜)[一二三四五六七日天]|"
    r"[零一二三四五六七八九十两\d]+(?:点|号|日|时|月)|\d{1,2}[:：]\d{2})"
)
_ADD_EVENT = re.compile(
    r"(?:排|约|腾|挤)(?:到|进|出|下|上|个|场|一|两|几|位|次|半|再)|"
    r"(?:加|插|塞|留|多来)(?:进|下|上)?(?:一|两|几|半)?(?:场|次|天|小时|节|堂|晚|段)|"
    r"(?:加|插|塞|留|多来)(?:进|下|上)?(?:一个?|个)?(?:会|活动|约|讲座|培训|班|课|访谈|演出)|"
    r"有空|空[闲档]|冲突|撞[期车]|能去|空出|方便吗|有时间|能安排|能否安排|有安排"
)
_CAPACITY = re.compile(r"还能|可以|是否|能不能|有余|再|空|安排|冲突|方便|档期|撞期")


def _frames(q: str, domain: str) -> set[str]:
    """Infer personal decisions from related roles even with novel objects."""
    found = set()
    ask = _QUESTION.search(q) or _CHOOSE.search(q)
    if domain == "food":
        adjust = _RECIPE.search(q)
        if ask and (
            (adjust and (_COMPOSE.search(q) or re.search(r"糖|甜", q)))
            or re.search(r"甜度|几分甜", q)
        ):
            found.add("less_sugar")
        if ask and _TASTE.search(q) and (_ORDER.search(q) or adjust):
            found.add("less_salt")
        if _INGEST.search(q) and _INGREDIENTS.search(q) and _INSPECT.search(q):
            found.add("no_peanut")
    elif domain == "travel":
        if _DIRECTION.search(q) or (
            _CHOOSE.search(q) and _VEHICLE.search(q) and _JOURNEY.search(q)
        ):
            found.add("few_steps")
        if ask and _LODGING.search(q) and (_ROOM.search(q) or _CHOOSE.search(q)):
            found.add("quiet")
    elif (
        domain == "schedule"
        and _WHEN.search(q)
        and _ADD_EVENT.search(q)
        and (_CAPACITY.search(q) or ask)
    ):
        found.add("busy")
    return found


def _task(query: str, domain: str) -> str | None:
    q = "".join(query.split()).strip("，,。.!！?？")
    if (
        len(q) < 2
        or _NOT_PERSONAL.search(q)
        or _REPRESENTATION.search(q)
        or (domain == "food" and _NON_CONSUMPTION.search(q))
    ):
        return None
    matches = _frames(q, domain)
    for code, topic in _TOPIC.items():
        if domain != _DOMAIN[code] or not topic.search(q):
            continue
        action = _ACTION.get(code)
        choice = code != "busy" and _CHOOSE.search(q)
        if topic.fullmatch(q) or choice or (action and action.search(q)):
            matches.add(code)
    # A hotel can be the destination of a route rather than a choice of room.
    if "few_steps" in matches and (
        _DIRECTION.search(q) or (_VEHICLE.search(q) and re.search(r"从|去|到|往", q))
    ):
        return "few_steps"
    return matches.pop() if len(matches) == 1 else None


def applicable(code: str, query: str, domain: str) -> bool:
    """Only a recognized decision can activate its corresponding saved code."""
    return code in _DOMAIN and _DOMAIN[code] == domain and _task(query, domain) == code


def prepare_raw(query: str, domain: str) -> Callable[[str, float], bool]:
    """Prepare one per-read predicate. Never cache the user's request."""
    if domain == "general":
        return lambda text, overlap: overlap > 0
    if domain == "food" and query.strip() == "推荐":
        # An open recommendation can use an explicit preference, not a fact.
        return lambda text, overlap: bool(re.search(r"喜欢|习惯|偏好|爱吃|爱喝", text))
    task = _task(query, domain)
    if task is None:
        return lambda text, overlap: False
    focus = _drinks(query) if task == "less_sugar" else set()
    topic = _TOPIC[task]

    def matches(text: str, overlap: float) -> bool:
        if focus:
            # An item-specific request excludes preferences for unrelated
            # items; a general sugar rule with no drink can still apply.
            other = _drinks(text)
            if other and focus.isdisjoint(other):
                return False
        return topic.search(text) is not None

    return matches


def raw_applicable(text: str, query: str, domain: str, overlap: float) -> bool:
    """Filter otherwise permitted source text, never turn it into a grant."""
    return prepare_raw(query, domain)(text, overlap)
