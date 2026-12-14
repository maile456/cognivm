"""Action-Constraint Impact Tagging & Scope/Modality Analyzer.

Solves the fundamental Retrieval Gap ("semantic similarity != cognitive relevance"):
Instead of embedding raw text for cosine similarity, both memory writes and
incoming queries are mapped onto a shared orthogonal set of Action-Impact Domains
(e.g., dietary, physical_exertion, travel_logistics, coding_style, budget).

In production, this analyzer can be backed by any LLM or lightweight classifier;
CogniVM ships with a fast, zero-dependency built-in heuristic engine so the full
architecture runs deterministically out-of-the-box in < 1 ms.
"""

from __future__ import annotations

from typing import Dict, List, Protocol, Sequence, Set, Tuple

from .types import Modality


# Action-Impact ontology: maps cognitive constraints & user tasks to shared impact axes.
# Notice how "bad knees" and "Japan trip" share `physical_exertion` with ZERO lexical overlap!
IMPACT_ONTOLOGY: Dict[str, Tuple[str, ...]] = {
    "physical_exertion": (
        # Constraints
        "膝盖", "腰椎", "腿脚", "轮椅", "体力", "久走", "爬山", "暴走", "关节",
        "knee", "back pain", "wheelchair", "stamina", "walking", "hike", "mobility",
        # Tasks that trigger physical exertion planning
        "旅游", "旅行", "自由行", "攻略", "徒步", "景点", "行程", "出游", "逛街",
        "trip", "travel", "itinerary", "tour", "vacation", "sightseeing", "japan", "日本",
    ),
    "dietary": (
        # Constraints
        "过敏", "忌口", "海鲜", "甲壳", "虾", "蟹", "花生", "素食", "乳糖", "辛辣", "不吃",
        "allergy", "allergic", "shellfish", "seafood", "vegan", "vegetarian", "gluten", "peanut",
        # Tasks that trigger dietary decisions
        "旅游", "旅行", "自由行", "攻略", "餐厅", "美食", "聚餐", "菜单", "晚饭", "吃什么",
        "trip", "travel", "itinerary", "restaurant", "dinner", "menu", "food", "japan", "日本",
    ),
    "beverages": (
        "咖啡", "喝美式", "拿铁", "奶茶", "果汁", "饮料", "饮品", "喝什么",
        "coffee", "espresso", "latte", "bubble tea", "juice", "beverage", "what to drink",
    ),
    "budget": (
        "预算", "便宜", "性价比", "省钱", "昂贵", "花销", "报价", "费用",
        "budget", "cheap", "cost", "price", "expensive", "affordable",
        "travel", "旅游", "自由行", "攻略", "itinerary", "vacation", "买",
    ),
    "coding_style": (
        "python", "rust", "go", "typescript", "代码", "编程", "架构", "重构", "函数",
        "type hints", "error", "api", "script", "refactor", "code", "coding", "工程",
    ),
    "communication_style": (
        "简洁", "直接", "别废话", "结构化", "表格", "语气", "风格", "汇报",
        "concise", "brief", "bullet", "tone", "style", "direct",
    ),
    "schedule": (
        "熬夜", "早起", "时差", "日程", "会议", "出差", "航班", "几点",
        "morning", "night", "schedule", "flight", "meeting", "timezone", "trip", "行程",
    ),
    "personal_life": (
        "前女友", "前任", "搬到", "上海", "大理", "分手", "家人", "女朋友", "朋友",
        "ex-girlfriend", "girlfriend", "moved to", "shanghai", "dali", "relationship",
    ),
}

_THIRD_PARTY_MARKERS: Tuple[Tuple[str, str], ...] = (
    ("女朋友", "person:girlfriend"),
    ("girlfriend", "person:girlfriend"),
    ("男朋友", "person:boyfriend"),
    ("boyfriend", "person:boyfriend"),
    ("同事", "person:colleague"),
    ("colleague", "person:colleague"),
    ("客户", "person:client"),
    ("client", "person:client"),
    ("妈妈", "person:mother"),
    ("爸爸", "person:father"),
    ("朋友", "person:friend"),
    ("friend", "person:friend"),
)

_FICTIONAL_MARKERS: Tuple[str, ...] = (
    "写一篇小说", "写个小说", "虚构", "故事里", "主角", "角色扮演",
    "write a novel", "fiction", "story about", "protagonist", "roleplay",
)

_HYPOTHETICAL_MARKERS: Tuple[str, ...] = (
    "假设", "假如", "如果我是", "what if", "hypothetically", "suppose",
)

_DELEGATION_PREPOSITIONS: Tuple[str, ...] = (
    "帮我给", "替我", "给我", "给爱吃", "for my", "for a", "替", "帮",
)


class ImpactAnalyzer(Protocol):
    """Pluggable interface for impact-tag extraction and scope/modality detection."""

    def extract_impact_tags(self, text: str) -> List[str]: ...

    def analyze_query_scope(self, query: str) -> Tuple[str, Modality]: ...


class DefaultImpactAnalyzer:
    """Fast (< 0.1 ms) deterministic Action-Constraint & Scope analyzer."""

    def __init__(self, extra_ontology: Dict[str, Sequence[str]] | None = None) -> None:
        self._ontology: Dict[str, Tuple[str, ...]] = dict(IMPACT_ONTOLOGY)
        if extra_ontology:
            for tag, keywords in extra_ontology.items():
                existing = self._ontology.get(tag, ())
                self._ontology[tag] = tuple(dict.fromkeys((*existing, *keywords)))

    def extract_impact_tags(self, text: str) -> List[str]:
        lower = text.lower()
        matched: List[str] = []
        for tag, keywords in self._ontology.items():
            if any(kw in lower for kw in keywords):
                matched.append(tag)
        return matched or ["general"]

    def analyze_query_scope(self, query: str) -> Tuple[str, Modality]:
        lower = query.lower()

        if any(m in lower for m in _FICTIONAL_MARKERS):
            return ("entity:fictional", Modality.FICTIONAL)

        if any(m in lower for m in _HYPOTHETICAL_MARKERS):
            return ("user:self", Modality.HYPOTHETICAL)

        # Check if the user is acting on behalf of a third party
        has_delegation = any(p in lower for p in _DELEGATION_PREPOSITIONS)
        for marker, entity_id in _THIRD_PARTY_MARKERS:
            if marker in lower and (has_delegation or f"给{marker}" in lower or f"for my {marker}" in lower):
                return (entity_id, Modality.THIRD_PARTY)

        return ("user:self", Modality.REAL)
