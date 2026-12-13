"""Low-cost procedural memory driven by explicit user corrections.

The register keeps an append-only local event stream and a compact summary for
each (entity, slot, modality, domain) scope. Repeated observations from one
session are idempotent. Explicit corrections supersede the previous winner
inside the same scope while preserving the audit trail.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Iterable

from .types import Modality


@dataclass(frozen=True, slots=True)
class CorrectionEvent:
    event_id: str
    session_id: str
    entity_id: str
    slot: str
    value: str
    modality: Modality
    domain: str
    kind: str
    temporary: bool
    expires_at_ms: int
    created_at_ms: int


@dataclass(slots=True)
class ProcedureRecord:
    slot: str
    value: str
    entity_id: str
    modality: Modality
    domain: str
    support_sessions: set[str] = field(default_factory=set)
    correction_count: int = 0
    contradiction_count: int = 0
    last_confirmed_ms: int = 0
    expires_at_ms: int = 0
    status: str = "tentative"
    source_event_ids: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status == "active"


def _valid_text(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")


class CorrectionRegister:
    """Deterministic correction state machine with a lexical query index."""

    def __init__(self, *, support_threshold: int = 2,
                 contradiction_threshold: int = 1) -> None:
        if type(support_threshold) is not int or support_threshold < 1:
            raise ValueError("support_threshold must be positive")
        if type(contradiction_threshold) is not int or contradiction_threshold < 1:
            raise ValueError("contradiction_threshold must be positive")
        self.support_threshold = support_threshold
        self.contradiction_threshold = contradiction_threshold
        self._events: list[CorrectionEvent] = []
        self._records: dict[tuple[str, str, Modality, str, str], ProcedureRecord] = {}
        self._slot_events: dict[tuple[str, str, Modality, str], list[CorrectionEvent]] = {}
        self._version: dict[tuple[str, str, Modality, str], int] = {}

    @staticmethod
    def _scope(entity_id: str, slot: str, modality: Modality, domain: str):
        _valid_text(entity_id, "entity_id")
        _valid_text(slot, "slot")
        _valid_text(domain, "domain")
        if not isinstance(modality, Modality):
            raise ValueError("modality must be a Modality")
        return entity_id, slot, modality, domain

    def _rebuild(self, scope) -> None:
        entity_id, slot, modality, domain = scope
        prefix = scope + ("",)
        keys = [key for key in self._records if key[:4] == scope]
        for key in keys:
            del self._records[key]
        events = self._slot_events.get(scope, [])
        for event in events:
            key = scope + (event.value,)
            record = self._records.setdefault(
                key,
                ProcedureRecord(slot, event.value, entity_id, modality, domain),
            )
            if event.session_id in record.support_sessions and event.kind == "assert":
                continue
            record.support_sessions.add(event.session_id)
            record.source_event_ids.append(event.event_id)
            record.last_confirmed_ms = max(record.last_confirmed_ms, event.created_at_ms)
            record.expires_at_ms = event.expires_at_ms
            if event.kind == "correct":
                record.correction_count += 1
                record.contradiction_count = 0
                for other_key, other in self._records.items():
                    if other_key[:4] == scope and other.value != event.value:
                        other.contradiction_count += 1
        self._recompute(scope)

    def _recompute(self, scope, now_ms: int | None = None) -> None:
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        candidates = [r for key, r in self._records.items() if key[:4] == scope]
        for record in candidates:
            if record.expires_at_ms and now_ms >= record.expires_at_ms:
                record.status = "expired"
            elif record.contradiction_count >= self.contradiction_threshold:
                record.status = "superseded"
            elif record.correction_count or len(record.support_sessions) >= self.support_threshold:
                record.status = "active"
            else:
                record.status = "tentative"
        active = [r for r in candidates if r.status == "active"]
        if active:
            winner = max(
                active,
                key=lambda r: (
                    r.correction_count,
                    len(r.support_sessions),
                    r.last_confirmed_ms,
                    r.value,
                ),
            )
            for record in active:
                if record is not winner:
                    record.status = "superseded"
        self._version[scope] = self._version.get(scope, 0) + 1

    def observe(self, *, session_id: str, slot: str, value: str,
                entity_id: str = "user:self",
                modality: Modality = Modality.REAL,
                domain: str = "general",
                correction: bool = False,
                temporary: bool = False,
                ttl_ms: int = 0,
                event_id: str | None = None,
                created_at_ms: int | None = None) -> ProcedureRecord:
        _valid_text(session_id, "session_id")
        _valid_text(value, "value")
        scope = self._scope(entity_id, slot, modality, domain)
        if type(ttl_ms) is not int or ttl_ms < 0:
            raise ValueError("ttl_ms must be nonnegative")
        now_ms = int(time.time() * 1000) if created_at_ms is None else created_at_ms
        expires = now_ms + ttl_ms if temporary and ttl_ms else 0
        event = CorrectionEvent(
            event_id=event_id or f"corr_{len(self._events):08d}",
            session_id=session_id,
            entity_id=entity_id,
            slot=slot,
            value=value,
            modality=modality,
            domain=domain,
            kind="correct" if correction else "assert",
            temporary=temporary,
            expires_at_ms=expires,
            created_at_ms=now_ms,
        )
        self._events.append(event)
        self._slot_events.setdefault(scope, []).append(event)
        self._rebuild(scope)
        return self._records[scope + (value,)]

    def revoke(self, event_id: str) -> bool:
        before = len(self._events)
        removed = [event for event in self._events if event.event_id == event_id]
        if not removed:
            return False
        self._events = [event for event in self._events if event.event_id != event_id]
        scope = self._scope(
            removed[0].entity_id, removed[0].slot,
            removed[0].modality, removed[0].domain,
        )
        self._slot_events[scope] = [
            event for event in self._slot_events[scope]
            if event.event_id != event_id
        ]
        self._rebuild(scope)
        return len(self._events) != before

    def forget_slot(self, slot: str, *, entity_id: str = "user:self",
                    modality: Modality = Modality.REAL,
                    domain: str = "general") -> int:
        scope = self._scope(entity_id, slot, modality, domain)
        removed = len(self._slot_events.pop(scope, []))
        self._rebuild(scope)
        self._version.pop(scope, None)
        return removed

    def active(self, *, entity_id: str = "user:self",
               modality: Modality = Modality.REAL,
               domain: str = "general", now_ms: int | None = None) -> list[ProcedureRecord]:
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        scopes = [scope for scope in self._slot_events if
                  scope[0] == entity_id and scope[2] == modality and scope[3] == domain]
        for scope in scopes:
            self._recompute(scope, now_ms)
        return [r for key, r in self._records.items()
                if key[0] == entity_id and key[2] == modality and key[3] == domain
                and r.active]

    @staticmethod
    def _tokens(text: str) -> set[str]:
        """Return small, deterministic lexical features for query matching.

        The register deliberately avoids an embedding or LLM call.  A tiny
        normalization step still lets common inflected slot names match a
        natural-language query, for example ``tests`` with ``test`` and
        ``responses`` with ``response``.  It is intentionally conservative so
        values remain exact strings in stored records.
        """
        normalized: set[str] = set()
        for token in re.findall(r"[^\W_]+", text):
            token = token.casefold()
            normalized.add(token)
            if len(token) > 3 and token.endswith("ies"):
                normalized.add(token[:-3] + "y")
            elif len(token) > 3 and token.endswith("s"):
                normalized.add(token[:-1])
        return normalized

    def recall(self, query: str, *, entity_id: str = "user:self",
               modality: Modality = Modality.REAL,
               domain: str = "general", limit: int = 8,
               now_ms: int | None = None) -> list[ProcedureRecord]:
        _valid_text(query, "query")
        if type(limit) is not int or limit < 0:
            raise ValueError("limit must be nonnegative")
        cues = self._tokens(query)
        candidates = self.active(
            entity_id=entity_id, modality=modality, domain=domain, now_ms=now_ms,
        )
        scored = []
        for record in candidates:
            overlap = len(cues & self._tokens(record.slot + " " + record.value))
            if overlap:
                scored.append((overlap, record.correction_count,
                               record.last_confirmed_ms, record))
        scored.sort(key=lambda row: row[:3], reverse=True)
        return [row[3] for row in scored[:limit]]

    def events(self) -> tuple[CorrectionEvent, ...]:
        return tuple(self._events)

    def version(self, *, entity_id: str = "user:self", slot: str,
                modality: Modality = Modality.REAL, domain: str = "general") -> int:
        return self._version.get(self._scope(entity_id, slot, modality, domain), 0)
