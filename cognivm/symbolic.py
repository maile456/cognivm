"""Exact Symbolic Store for lossless high-entropy facts.

High-entropy identifiers (IP addresses, dates, license plates, contract amounts,
server ports, code variables) must never be subjected to lossy summarization or
neural compression. They live in a deterministic symbolic index with 100% recall.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional, Tuple

from .types import ExactFact, Modality, ScopeHeader, new_id


# Deterministic extractors for common high-entropy factual tokens
_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("ip_address", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")),
    ("date", re.compile(r"\b\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\b")),
    ("amount", re.compile(r"(?:[$¥€£]|RMB|USD)\s*\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:元|美元|万|千)\b")),
    ("identifier", re.compile(r"\b[A-Z]{2,5}-\d{3,8}\b")),
    ("license_plate", re.compile(r"[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][A-Z0-9]{5,6}")),
]


class ExactSymbolicStore:
    """In-memory deterministic key-value & inverted store for exact facts."""

    def __init__(self) -> None:
        self._facts: Dict[str, ExactFact] = {}
        # A story date must not overwrite a real date before filtering at read time.
        self._by_key: Dict[Tuple[str, Modality, str, str], str] = {}

    def put(
        self,
        *,
        key: str,
        value: str,
        entity_id: str = "user:self",
        category: str = "general",
        source_event_id: str = "",
        modality: Modality = Modality.REAL,
        domain: str = "general",
    ) -> ExactFact:
        index = entity_id, modality, domain, key.strip().lower()
        existing_id = self._by_key.get(index)
        now = int(time.time() * 1000)
        if existing_id and existing_id in self._facts:
            fact = self._facts[existing_id]
            fact.value = value
            fact.category = category
            fact.source_event_id = source_event_id
            fact.updated_at_ms = now
            fact.retracted = False
            return fact

        fact = ExactFact(
            fact_id=new_id("fact"),
            key=key.strip(),
            value=value.strip(),
            entity_id=entity_id,
            category=category,
            source_event_id=source_event_id,
            updated_at_ms=now,
            modality=modality,
            domain=domain,
        )
        self._facts[fact.fact_id] = fact
        self._by_key[index] = fact.fact_id
        return fact

    def auto_extract(
        self, text: str, entity_id: str, source_event_id: str, *,
        modality: Modality = Modality.REAL, domain: str = "general",
    ) -> List[ExactFact]:
        """Automatically capture high-entropy tokens so they are never lost."""
        extracted: List[ExactFact] = []
        for category, pattern in _PATTERNS:
            for idx, match in enumerate(pattern.findall(text)):
                key = f"{category}_{idx}" if idx > 0 else category
                extracted.append(
                    self.put(
                        key=key,
                        value=match,
                        entity_id=entity_id,
                        category=category,
                        source_event_id=source_event_id,
                        modality=modality,
                        domain=domain,
                    )
                )
        return extracted

    def query(
        self,
        query_text: str,
        entity_id: Optional[str] = None,
        limit: int = 8,
        *,
        scope: Optional[ScopeHeader] = None,
    ) -> List[ExactFact]:
        """Retrieve matching exact facts by lexical/category overlap."""
        q_lower = query_text.lower()
        q_tokens = set(re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]{2,}", q_lower))
        scored: List[Tuple[int, ExactFact]] = []

        for fact in self._facts.values():
            if fact.retracted:
                continue
            if entity_id and fact.entity_id != entity_id:
                continue
            if scope is not None and not scope.matches(fact):
                continue
            score = 0
            key_l = fact.key.lower()
            val_l = fact.value.lower()
            cat_l = fact.category.lower()

            if key_l in q_lower or val_l in q_lower:
                score += 5
            if cat_l in q_lower:
                score += 3
            # Category hint triggers (e.g., "IP", "车牌", "日期", "服务器", "金额")
            hints = {
                "ip_address": ("ip", "服务器", "server", "host", "端口", "port", "ssh"),
                "license_plate": ("车牌", "plate", "car", "车"),
                "date": ("日期", "时间", "几号", "date", "when", "哪天"),
                "amount": ("多少钱", "预算", "价格", "金额", "cost", "price", "budget"),
            }
            for h in hints.get(fact.category, ()):
                if h in q_lower:
                    score += 3
            fact_tokens = set(re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]{2,}", f"{key_l} {val_l}"))
            score += len(q_tokens & fact_tokens)
            if score > 0:
                scored.append((score, fact))

        scored.sort(key=lambda item: (-item[0], -item[1].updated_at_ms))
        return [f for _, f in scored[:limit]]

    def list_active(self) -> List[ExactFact]:
        return [f for f in self._facts.values() if not f.retracted]

    def retract(self, fact_id: str) -> bool:
        fact = self._facts.get(fact_id)
        if not fact or fact.retracted:
            return False
        self._by_key.pop((fact.entity_id, fact.modality, fact.domain, fact.key.strip().lower()), None)
        self._facts.pop(fact_id)
        fact.retracted = True
        fact.key = fact.value = ""
        return True
