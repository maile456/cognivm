"""Core immutable data contracts for CogniVM (Cognitive Virtual Memory OS)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set
import time
import uuid


def new_id(prefix: str = "evt") -> str:
    """Generate a compact time-sortable unique identifier."""
    ts_ms = int(time.time() * 1000)
    return f"{prefix}_{ts_ms:013d}_{uuid.uuid4().hex[:8]}"


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimator (works for both CJK and Latin text)."""
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return max(1, int(cjk * 1.3 + other / 3.8))


class TrustTier(str, Enum):
    """Information flow trust levels for Soft-Taint Isolation."""

    USER_DIRECT = "user_direct"          # Direct user statement
    USER_ENDORSED = "user_endorsed"      # External content explicitly/implicitly adopted by user
    VERIFIED_TOOL = "verified_tool"      # Trusted internal tool output
    UNTRUSTED_WEB = "untrusted_web"      # External web / 3rd-party docs (sandboxed)
    EPHEMERAL_TASK = "ephemeral_task"    # One-off noise (translation/formatting)


class Modality(str, Enum):
    """Cognitive modality boundary to prevent projection errors."""

    REAL = "real"
    HYPOTHETICAL = "hypothetical"
    FICTIONAL = "fictional"
    THIRD_PARTY = "third_party"


class EpistemicStatus(str, Enum):
    """Grounded consolidation lifecycle state."""

    ASSUMED = "assumed"        # Unverified model prior
    TENTATIVE = "tentative"    # Extracted hypothesis awaiting external feedback
    CONFIRMED = "confirmed"    # Verified by user feedback / direct high-certainty rule
    RETRACTED = "retracted"    # Superseded or explicitly unlearned


class MemoryTier(str, Enum):
    """Virtual memory hierarchy tier."""

    L1_CORE = "l1_core"        # Resident Core Profile (<= 2K tokens, pinned KV prefix)
    L2_PAGED = "l2_paged"      # On-demand Action-Constraint Cognitive Pages
    L3_COLD = "l3_cold"        # Immutable Cold Ledger (append-only encrypted archive)


@dataclass(frozen=True)
class ScopeHeader:
    """Hard entity & modality scope attached to every cognitive entry."""

    entity_id: str = "user:self"
    modality: Modality = Modality.REAL
    domain: str = "general"
    valid_from_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    valid_until_ms: int = 0  # 0 = indefinite

    def matches(self, source: "ScopeHeader | ExactFact") -> bool:
        """Match a query to a stored scope, independently of display consent.

        A delegated query can use a real fact about that same other person,
        never a fact about the requester. Fiction and hypotheses are distinct.
        """
        if self.entity_id != source.entity_id or self.domain != source.domain:
            return False
        return self.modality == source.modality or (
            self.modality == Modality.THIRD_PARTY
            and self.entity_id != "user:self"
            and source.modality == Modality.REAL
        )


@dataclass
class MemoryEvent:
    """Immutable source-of-truth event stored in the Cold Ledger."""

    event_id: str
    lamport_ts: int
    session_id: str
    trust_tier: TrustTier
    scope: ScopeHeader
    status: EpistemicStatus
    content: str
    impact_tags: List[str] = field(default_factory=list)
    encryption_key_id: str = ""
    shredded: bool = False
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))


@dataclass
class ExactFact:
    """Lossless high-entropy symbolic fact (IPs, dates, amounts, identifiers)."""

    fact_id: str
    key: str
    value: str
    entity_id: str
    category: str
    source_event_id: str
    updated_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    retracted: bool = False
    modality: Modality = Modality.REAL
    domain: str = "general"


@dataclass
class ScratchpadEntry:
    """Sandboxed external/untrusted content awaiting implicit or explicit user endorsement."""

    entry_id: str
    session_id: str
    source_url_or_tool: str
    content: str
    impact_tags: List[str]
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    endorsed: bool = False


@dataclass
class CognitiveEntry:
    """A single structured rule, constraint, or preference inside a Cognitive Page."""

    entry_id: str
    content: str
    scope: ScopeHeader
    impact_tags: List[str]
    status: EpistemicStatus
    source_event_ids: List[str] = field(default_factory=list)
    reinforcement_count: int = 1
    priority: float = 1.0  # Higher = more likely to stay in L1 Core Resident
    last_accessed_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    created_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))

    @property
    def token_count(self) -> int:
        return estimate_tokens(self.content)


@dataclass
class CompiledKVPage:
    """Model-specific disposable Prefix KV-Cache handle for a Cognitive Page."""

    page_id: str
    tier: MemoryTier
    base_model_version: str
    prefix_hash: str
    token_count: int
    rendered_text: str
    entry_ids: List[str]
    compiled_at_ms: int
    dirty: bool = False


@dataclass
class RecallBundle:
    """Result returned on the Hot Path for injection into the LLM inference engine."""

    query: str
    detected_entity: str
    detected_modality: Modality
    detected_impact_tags: List[str]
    l1_core_page: Optional[CompiledKVPage]
    l2_paged_blocks: List[CompiledKVPage]
    exact_facts: List[ExactFact]
    kv_cache_hits: int
    kv_cache_misses: int
    hot_path_latency_ms: float
    procedure_records: List[object] = field(default_factory=list)

    desk_memories: List[str] = field(default_factory=list)

    def render_system_prefix(self) -> str:
        """Render the complete model-agnostic structured prefix (deduplicated)."""
        sections: List[str] = []
        seen_lines: Set[str] = set()

        def _append_dedup(block: str) -> None:
            lines = block.strip().splitlines()
            if not lines:
                return
            header, body = lines[0], lines[1:]
            kept = [ln for ln in body if ln not in seen_lines]
            if not kept:
                return
            seen_lines.update(kept)
            sections.append("\n".join([header, *kept]))

        if self.l1_core_page and self.l1_core_page.rendered_text.strip():
            _append_dedup(self.l1_core_page.rendered_text)
        for page in self.l2_paged_blocks:
            if page.rendered_text.strip():
                _append_dedup(page.rendered_text)
        if self.exact_facts:
            lines = ["[EXACT SYMBOLIC FACTS]"]
            for f in self.exact_facts:
                lines.append(f"- ({f.entity_id} | {f.category}) {f.key}: {f.value}")
            sections.append("\n".join(lines))
        if self.desk_memories:
            sections.append("[APPROVED DESK MEMORY]\n- " + "\n- ".join(self.desk_memories))
        if self.procedure_records:
            lines = ["[ACTIVE PROCEDURAL MEMORY]"]
            for record in self.procedure_records:
                lines.append(
                    f"- {record.slot} = {record.value} "
                    f"(support={len(record.support_sessions)}, "
                    f"corrections={record.correction_count})"
                )
            sections.append("\n".join(lines))
        return "\n\n".join(sections)


@dataclass
class UnlearningCandidate:
    """A direct or indirect ripple memory item surfaced for transparent user review."""

    item_type: str  # "cognitive_entry" | "exact_fact" | "ledger_event"
    item_id: str
    snippet: str
    relation: str  # "direct_match" | "indirect_ripple"
    confidence: float


@dataclass
class UnlearningReport:
    """Auditable receipt produced after Zero-Ripple Unlearning completes."""

    query_topic: str
    shredded_event_ids: List[str]
    removed_entry_ids: List[str]
    removed_fact_ids: List[str]
    recompiled_page_ids: List[str]
    elapsed_ms: float
    revoked_procedure_ids: List[str] = field(default_factory=list)
    residual_event_ids: List[str] = field(default_factory=list)
