"""Low-cost procedural memory driven by explicit user corrections.

The register keeps an revocable local event stream and a compact summary for
each (entity, slot, modality, domain) scope. Repeated observations from one
session are idempotent. Explicit corrections supersede the previous winner
inside the same scope while preserving the audit trail.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable, Mapping
import re
import time
from collections import defaultdict

from .types import Modality, new_id


def procedure_slot(content: str) -> str | None:
    """Classify explicit corrections only; never infer permanence from a mention."""
    low = content.casefold()
    markers = (
        "改成", "改用", "更正", "不要再", "不再", "以后都",
        "switch to", "from now on", "no longer", "correction",
    )
    if not any(marker in low for marker in markers) and not ("use " in low and " instead" in low):
        return None
    if any(word in low for word in ("format", "格式", "style", "风格")):
        return "output_style"
    if any(word in low for word in ("architect", "架构", "framework")):
        return "architecture"
    if "test" in low or "测试" in low:
        return "testing"
    return "procedure"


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


Scope = tuple[str, str, Modality, str]


@dataclass(slots=True)
class _Slot:
    history: dict[str, CorrectionEvent] = field(default_factory=dict)
    durable: dict[str, ProcedureRecord] = field(default_factory=dict)
    overrides: list[CorrectionEvent] = field(default_factory=list)
    winner: ProcedureRecord | None = None
    terms: set[str] = field(default_factory=set)


class CorrectionRegister:
    """One decision per scoped slot, in append order. Time controls leases only.

    Ordinary observations count once per session and value. Corrections are
    actions, so two distinct corrections in one session still take effect.
    A temporary override is never evidence for or against the durable policy.
    """

    def __init__(self, *, support_threshold: int = 2, contradiction_threshold: int = 1):
        for n in (support_threshold, contradiction_threshold):
            if type(n) is not int or n < 1:
                raise ValueError('thresholds must be positive integers')
        self.support_threshold = support_threshold
        self.contradiction_threshold = contradiction_threshold
        self._events: dict[str, CorrectionEvent] = {}
        self._slots: dict[Scope, _Slot] = {}
        self._version: dict[Scope, int] = {}
        self._postings = defaultdict(set)

    @staticmethod
    def _scope(entity_id, slot, modality, domain) -> Scope:
        for text, name in ((entity_id, 'entity_id'), (slot, 'slot'), (domain, 'domain')):
            _valid_text(text, name)
        if not isinstance(modality, Modality):
            raise ValueError('modality must be a Modality')
        return entity_id, slot, modality, domain

    @staticmethod
    def _copy(r):
        # Snapshots returned to callers cannot mutate the live index.
        return replace(r, support_sessions=r.support_sessions.copy(),
                       source_event_ids=r.source_event_ids.copy())

    @staticmethod
    def _overlay(e):
        return ProcedureRecord(e.slot, e.value, e.entity_id, e.modality, e.domain,
                               {e.session_id}, int(e.kind == 'correct'), 0,
                               e.created_at_ms, e.expires_at_ms, 'active', [e.event_id])

    def _apply(self, state, e):
        state.history[e.event_id] = e
        if e.temporary:
            state.overrides.append(e)
            return self._overlay(e)
        r = state.durable.setdefault(e.value, ProcedureRecord(
            e.slot, e.value, e.entity_id, e.modality, e.domain))
        if e.kind == 'assert' and e.session_id in r.support_sessions:
            return r
        r.support_sessions.add(e.session_id)
        r.source_event_ids.append(e.event_id)
        r.last_confirmed_ms = e.created_at_ms
        if e.kind == 'correct':
            r.correction_count += 1
            r.contradiction_count = 0
            for other in state.durable.values():
                if other is not r:
                    other.contradiction_count += 1
        # Ordered by insertion for equal support and timestamp. Reassigning
        # the key moves this occurrence to the end without touching duplicates.
        del state.durable[e.value]
        state.durable[e.value] = r
        best = None
        best_score = None
        for candidate in state.durable.values():
            if candidate.contradiction_count >= self.contradiction_threshold:
                candidate.status = 'superseded'
            elif not candidate.correction_count and len(candidate.support_sessions) < self.support_threshold:
                candidate.status = 'tentative'
            else:
                candidate.status = 'superseded'
                score = (candidate.correction_count, len(candidate.support_sessions), candidate.last_confirmed_ms)
                if best is None or score >= best_score:
                    best, best_score = candidate, score
        if best is not None:
            best.status = 'active'
        state.winner = best
        return r

    def _index(self, scope, old_terms):
        state = self._slots.get(scope)
        entity, slot, modality, domain = scope
        terms = state.terms if state else set()
        for t in old_terms - terms:
            key = entity, modality, domain, t
            self._postings[key].remove(scope)
            if not self._postings[key]:
                del self._postings[key]
        for t in terms - old_terms:
            self._postings[entity, modality, domain, t].add(scope)
        self._version[scope] = self._version.get(scope, 0) + 1

    @staticmethod
    def validate(*, session_id, value, temporary, ttl_ms, correction):
        _valid_text(session_id, 'session_id')
        _valid_text(value, 'value')
        if type(temporary) is not bool or type(correction) is not bool:
            raise ValueError('temporary and correction must be boolean')
        if type(ttl_ms) is not int or ttl_ms < 0 or temporary != (ttl_ms > 0):
            raise ValueError('temporary events require a positive ttl_ms, durable events require zero')

    def observe(self, *, session_id: str, slot: str, value: str,
                entity_id: str = 'user:self', modality: Modality = Modality.REAL,
                domain: str = 'general', correction: bool = False,
                temporary: bool = False, ttl_ms: int = 0, event_id: str | None = None,
                created_at_ms: int | None = None) -> ProcedureRecord:
        self.validate(session_id=session_id, value=value, temporary=temporary,
                      ttl_ms=ttl_ms, correction=correction)
        scope = self._scope(entity_id, slot, modality, domain)
        now = time.time_ns() // 1_000_000 if created_at_ms is None else created_at_ms
        if type(now) is not int or now < 0:
            raise ValueError('invalid event time')
        if event_id is None:
            while event_id is None or event_id in self._events:
                event_id = new_id("corr")
        _valid_text(event_id, 'event_id')
        if event_id in self._events:
            raise ValueError('duplicate event_id')
        e = CorrectionEvent(event_id, session_id, entity_id, slot, value, modality,
                            domain, 'correct' if correction else 'assert', temporary,
                            now + ttl_ms if temporary else 0, now)
        self._events[event_id] = e
        state = self._slots.setdefault(scope, _Slot())
        record = self._apply(state, e)
        old = state.terms
        state.terms = old | self._tokens(slot + ' ' + value)
        self._index(scope, old)
        return self._copy(record)

    def revoke(self, event_id: str) -> bool:
        e = self._events.pop(event_id, None)
        if e is None:
            return False
        scope = e.entity_id, e.slot, e.modality, e.domain
        old = self._slots.pop(scope)
        del old.history[event_id]
        if old.history:
            state = self._slots[scope] = _Slot()
            for other in old.history.values():
                self._apply(state, other)
                state.terms.update(self._tokens(other.slot + ' ' + other.value))
        self._index(scope, old.terms)
        return True

    def forget_slot(self, slot: str, *, entity_id: str = 'user:self',
                    modality: Modality = Modality.REAL, domain: str = 'general') -> int:
        scope = self._scope(entity_id, slot, modality, domain)
        state = self._slots.pop(scope, None)
        if state is None:
            return 0
        for key in state.history:
            del self._events[key]
        self._index(scope, state.terms)
        return len(state.history)

    def _visible(self, state, now):
        for e in reversed(state.overrides):
            if e.created_at_ms <= now < e.expires_at_ms:
                return self._overlay(e)
        return state.winner

    def active(self, *, entity_id: str = 'user:self', modality: Modality = Modality.REAL,
               domain: str = 'general', now_ms: int | None = None) -> list[ProcedureRecord]:
        now = time.time_ns() // 1_000_000 if now_ms is None else now_ms
        return [self._copy(r) for (entity, slot, mode, group), state in sorted(self._slots.items())
                if (entity, mode, group) == (entity_id, modality, domain)
                and (r := self._visible(state, now)) is not None]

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
        # Chinese slots have no whitespace boundary in e.g. 请按格式回复.
        # Expand only the query, never stored values: a whole indexed word
        # must occur, not just a shared character. Bound work for long inputs.
        for run in re.findall(r"[\u4e00-\u9fff]{2,}", query):
            for size in range(2, min(len(run), 8) + 1):
                cues.update(run[i:i+size] for i in range(len(run) - size + 1))
        now = time.time_ns() // 1_000_000 if now_ms is None else now_ms
        scopes = set()
        for cue in cues:
            scopes.update(self._postings.get((entity_id, modality, domain, cue), ()))
        scored = []
        for scope in scopes:
            r = self._visible(self._slots[scope], now)
            if r is None:
                continue
            # Historical postings are only candidates. Recheck the visible value.
            overlap = len(cues & self._tokens(r.slot + ' ' + r.value))
            if overlap:
                scored.append((-overlap, -r.correction_count, -r.last_confirmed_ms, r.slot, r))
        return [self._copy(item[-1]) for item in sorted(scored)[:limit]]

    def events(self) -> tuple[CorrectionEvent, ...]:
        return tuple(self._events.values())

    def export_events(self) -> list[dict[str, object]]:
        """Return a JSON-compatible event snapshot in arrival order."""
        return [
            {
                "event_id": event.event_id,
                "session_id": event.session_id,
                "entity_id": event.entity_id,
                "slot": event.slot,
                "value": event.value,
                "modality": event.modality.value,
                "domain": event.domain,
                "correction": event.kind == "correct",
                "temporary": event.temporary,
                "ttl_ms": (
                    event.expires_at_ms - event.created_at_ms
                    if event.temporary else 0
                ),
                "created_at_ms": event.created_at_ms,
            }
            for event in self._events.values()
        ]

    def load_events(self, events: Iterable[Mapping[str, object]]) -> int:
        """Replay a previously exported snapshot into an empty register."""
        if self._events:
            raise ValueError("load_events requires an empty register")
        count = 0
        for raw in events:
            self.observe(
                session_id=str(raw["session_id"]),
                slot=str(raw["slot"]),
                value=str(raw["value"]),
                entity_id=str(raw.get("entity_id", "user:self")),
                modality=Modality(str(raw.get("modality", Modality.REAL.value))),
                domain=str(raw.get("domain", "general")),
                correction=bool(raw.get("correction", False)),
                temporary=bool(raw.get("temporary", False)),
                ttl_ms=int(raw.get("ttl_ms", 0)),
                event_id=str(raw["event_id"]),
                created_at_ms=int(raw["created_at_ms"]),
            )
            count += 1
        return count

    def version(self, *, entity_id: str = 'user:self', slot: str,
                modality: Modality = Modality.REAL, domain: str = 'general') -> int:
        """Write revision only. A cached result must separately respect TTL."""
        return self._version.get(self._scope(entity_id, slot, modality, domain), 0)
