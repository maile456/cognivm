"""CogniVM — Cognitive Virtual Memory OS for LLMs.

High-level orchestrator uniting:
- L3 Immutable Cold Ledger (append-only + Crypto-Shredding)
- Exact Symbolic Store (100% lossless high-entropy facts)
- Soft-Taint Workspace Scratchpad (defends against indirect prompt injection)
- Grounded Delayed-Feedback Consolidator (Tentative -> Confirmed)
- L1/L2 Virtual Memory Pager & Prefix KV-Cache Manager
- Zero-Ripple Transparent Unlearner
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .action_index import DefaultImpactAnalyzer, ImpactAnalyzer
from .consolidation import GroundedConsolidator
from .ledger import ImmutableColdLedger
from .paging import VirtualMemoryPager
from .preferences import PreferenceMemory
from .correction_memory import CorrectionRegister
from .sandbox import WorkspaceScratchpad
from .symbolic import ExactSymbolicStore
from .types import (
    CognitiveEntry,
    EpistemicStatus,
    ExactFact,
    MemoryEvent,
    MemoryTier,
    Modality,
    RecallBundle,
    ScopeHeader,
    ScratchpadEntry,
    TrustTier,
    UnlearningCandidate,
    UnlearningReport,
    new_id,
)
from .unlearning import ZeroRippleUnlearner


class CogniVM:
    """Cognitive Virtual Memory Operating System for Large Language Models."""

    def __init__(
        self,
        *,
        db_path: str = ":memory:",
        base_model_version: str = "gemini-4-v1",
        l1_token_budget: int = 2000,
        confirmation_threshold: int = 2,
        impact_analyzer: Optional[ImpactAnalyzer] = None,
    ) -> None:
        self.ledger = ImmutableColdLedger(db_path=db_path)
        self.symbolic = ExactSymbolicStore()
        self.scratchpad = WorkspaceScratchpad()
        self.analyzer: ImpactAnalyzer = impact_analyzer or DefaultImpactAnalyzer()
        self.consolidator = GroundedConsolidator(
            confirmation_threshold=confirmation_threshold
        )
        self.pager = VirtualMemoryPager(
            base_model_version=base_model_version,
            l1_token_budget=l1_token_budget,
        )
        # Explicit ingestion keeps structured preferences separate from chat logs.
        self.preferences = PreferenceMemory()
        self.corrections = CorrectionRegister(support_threshold=2)
        self._corrections_path = (
            None
            if db_path == ":memory:"
            else Path(f"{db_path}.procedures.json")
        )
        self._load_corrections()
        self.unlearner = ZeroRippleUnlearner(
            ledger=self.ledger,
            symbolic=self.symbolic,
            pager=self.pager,
            consolidator=self.consolidator,
        )

    # ------------------------------------------------------------------
    # Write Path (Soft-Taint Gate + Cold Ledger + Symbolic + Consolidation)
    # ------------------------------------------------------------------

    def ingest(
        self,
        content: str,
        *,
        session_id: str = "default",
        trust_tier: TrustTier = TrustTier.USER_DIRECT,
        entity_id: str = "user:self",
        modality: Modality = Modality.REAL,
        domain: str = "general",
        impact_tags: Optional[List[str]] = None,
        hard_constraint: bool = False,
        immediate_confirm: bool = False,
        priority: float = 1.0,
        source: str = "chat",
    ) -> Dict[str, object]:
        """Ingest a message or external document through the Soft-Taint Gate."""
        tags = list(impact_tags) if impact_tags else self.analyzer.extract_impact_tags(content)
        scope = ScopeHeader(entity_id=entity_id, modality=modality, domain=domain)

        # 1. Soft-Taint Isolation: External untrusted inputs go ONLY to Workspace Scratchpad
        if trust_tier == TrustTier.UNTRUSTED_WEB:
            staged = self.scratchpad.stage(
                session_id=session_id,
                source=source,
                content=content,
                impact_tags=tags,
            )
            return {
                "routed_to": "workspace_scratchpad",
                "scratchpad_entry": staged,
                "event": None,
                "cognitive_entry": None,
            }

        # 2. Ephemeral tasks go ONLY to Cold Ledger (never pollute cognitive pages)
        if trust_tier == TrustTier.EPHEMERAL_TASK:
            event = self.ledger.append(
                session_id=session_id,
                trust_tier=trust_tier,
                scope=scope,
                status=EpistemicStatus.ASSUMED,
                content=content,
                impact_tags=tags,
            )
            return {
                "routed_to": "cold_ledger_only",
                "event": event,
                "cognitive_entry": None,
            }

        # 3. Trusted Path (USER_DIRECT / USER_ENDORSED / VERIFIED_TOOL)
        initial_status = (
            EpistemicStatus.CONFIRMED
            if (hard_constraint or immediate_confirm)
            else EpistemicStatus.TENTATIVE
        )
        event = self.ledger.append(
            session_id=session_id,
            trust_tier=trust_tier,
            scope=scope,
            status=initial_status,
            content=content,
            impact_tags=tags,
        )

        self._record_procedure_event(
            content,
            event_id=event.event_id,
            session_id=session_id,
            entity_id=entity_id,
            modality=modality,
            domain=domain,
        )

        # Auto-extract lossless high-entropy facts into Exact Symbolic Store
        exact_facts = self.symbolic.auto_extract(content, entity_id, event.event_id)

        # Mount directly if hard_constraint / immediate_confirm, else stage as Tentative
        cognitive_entry: Optional[CognitiveEntry] = None
        mounted_tier: Optional[MemoryTier] = None

        if initial_status == EpistemicStatus.CONFIRMED:
            # Write-Time Belief Superseding: if this update overturns a prior belief
            # (e.g. moved cities, switched OS, changed diet), supersede stale active entries
            # while preserving full immutable history in the Cold Ledger.
            self._supersede_conflicting(content, entity_id)
            cognitive_entry = CognitiveEntry(
                entry_id=new_id("cog"),
                content=content.strip(),
                scope=scope,
                impact_tags=tags,
                status=EpistemicStatus.CONFIRMED,
                source_event_ids=[event.event_id],
                priority=max(priority, 2.0) if hard_constraint else priority,
            )
            target = MemoryTier.L1_CORE if hard_constraint else MemoryTier.L2_PAGED
            mounted_tier = self.pager.upsert_entry(cognitive_entry, target_tier=target)
        else:
            cognitive_entry = self.consolidator.propose_hypothesis(
                content=content,
                scope=scope,
                impact_tags=tags,
                source_event_id=event.event_id,
                priority=priority,
            )

        return {
            "routed_to": mounted_tier.value if mounted_tier else "tentative_hypothesis",
            "event": event,
            "exact_facts": exact_facts,
            "cognitive_entry": cognitive_entry,
        }

    def endorse_scratchpad_item(
        self,
        session_id: str,
        scratchpad_entry_id: str,
        *,
        user_note: Optional[str] = None,
        hard_constraint: bool = False,
        immediate_confirm: bool = True,
    ) -> Optional[Dict[str, object]]:
        """Implicit/explicit Declassification Gate: promote adopted external content."""
        staged = self.scratchpad.endorse(session_id, scratchpad_entry_id)
        if not staged:
            return None
        adopted_text = user_note if user_note else staged.content
        return self.ingest(
            adopted_text,
            session_id=session_id,
            trust_tier=TrustTier.USER_ENDORSED,
            impact_tags=staged.impact_tags,
            hard_constraint=hard_constraint,
            immediate_confirm=immediate_confirm,
            source=f"endorsed:{staged.source_url_or_tool}",
        )

    def record_exact_fact(
        self,
        key: str,
        value: str,
        *,
        entity_id: str = "user:self",
        category: str = "general",
        session_id: str = "default",
    ) -> ExactFact:
        """Explicitly store a lossless exact symbolic fact."""
        event = self.ledger.append(
            session_id=session_id,
            trust_tier=TrustTier.USER_DIRECT,
            scope=ScopeHeader(entity_id=entity_id, modality=Modality.REAL, domain=category),
            status=EpistemicStatus.CONFIRMED,
            content=f"{key}: {value}",
            impact_tags=[category],
        )
        return self.symbolic.put(
            key=key,
            value=value,
            entity_id=entity_id,
            category=category,
            source_event_id=event.event_id,
        )

    def confirm_feedback(
        self,
        entry_id: str,
        *,
        positive: bool = True,
        explicit_confirm: bool = False,
        promote_to_l1: bool = False,
    ) -> Optional[CognitiveEntry]:
        """Provide grounded external feedback to promote or reject a tentative hypothesis."""
        promoted = self.consolidator.record_feedback(
            entry_id, positive=positive, explicit_confirm=explicit_confirm
        )
        if promoted:
            tier = MemoryTier.L1_CORE if promote_to_l1 else MemoryTier.L2_PAGED
            self.pager.upsert_entry(promoted, target_tier=tier)
        return promoted

    # ------------------------------------------------------------------
    # Read Path (Hot Path: Scope Isolation + Action-Constraint Paging + Exact Store)
    # ------------------------------------------------------------------

    def _supersede_conflicting(self, new_content: str, entity_id: str) -> int:
        """Retire stale beliefs on the Hot Path when a clear state update arrives."""
        low = new_content.lower()
        update_markers = (
            "不再", "改口", "搬到", "定居", "刚换了", "全面转向", "改喝", "现在开始",
            "moved to", "switched to", "no longer", "now use",
        )
        if not any(m in low for m in update_markers):
            return 0

        slot_groups = (
            ("纯素", "吃素", "不吃肉", "牛肉", "鸡肉", "vegan", "vegetarian"),
            ("住在", "北京", "上海", "杭州", "深圳", "广州", "搬到", "定居", "live in", "moved to"),
            ("windows", "powershell", "macos", "macbook", "linux", "zsh", "主力开发机"),
            ("咖啡", "美式", "拿铁", "coffee", "espresso"),
        )
        active_slots = [grp for grp in slot_groups if any(k in low for k in grp)]
        if not active_slots:
            return 0

        to_remove: List[str] = []
        for entry in list(self.pager.all_entries()):
            if entry.scope.entity_id != entity_id:
                continue
            e_low = entry.content.lower()
            for grp in active_slots:
                if any(k in e_low for k in grp):
                    to_remove.append(entry.entry_id)
                    break

        for eid in to_remove:
            self.pager.remove_entry(eid)
        return len(to_remove)

    def recall(
        self,
        query: str,
        *,
        entity_override: Optional[str] = None,
        modality_override: Optional[Modality] = None,
        domain_override: Optional[str] = None,
        now_ms: Optional[int] = None,
    ) -> RecallBundle:
        """Execute Hot-Path Virtual Memory recall."""
        t0 = time.perf_counter()

        detected_entity, detected_modality = self.analyzer.analyze_query_scope(query)
        entity = entity_override or detected_entity
        modality = modality_override or detected_modality
        domain = domain_override or "general"
        impact_tags = self.analyzer.extract_impact_tags(query)

        l1_page, l2_pages, kv_hits, kv_misses = self.pager.fetch_pages(
            entity_id=entity,
            modality=modality,
            impact_tags=impact_tags,
        )

        # Query Exact Symbolic Store only in non-fictional modalities
        exact_facts = (
            []
            if modality == Modality.FICTIONAL
            else self.symbolic.query(query, entity_id=entity)
        )
        procedure_records = self.corrections.recall(
            query,
            entity_id=entity,
            modality=modality,
            domain=domain,
            now_ms=now_ms,
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return RecallBundle(
            query=query,
            detected_entity=entity,
            detected_modality=modality,
            detected_impact_tags=impact_tags,
            l1_core_page=l1_page,
            l2_paged_blocks=l2_pages,
            exact_facts=exact_facts,
            kv_cache_hits=kv_hits,
            kv_cache_misses=kv_misses,
            hot_path_latency_ms=latency_ms,
            procedure_records=procedure_records,
        )

    def record_procedure(
        self,
        slot: str,
        value: str,
        *,
        session_id: str = "default",
        entity_id: str = "user:self",
        modality: Modality = Modality.REAL,
        domain: str = "general",
        correction: bool = False,
        temporary: bool = False,
        ttl_ms: int = 0,
        event_id: Optional[str] = None,
        created_at_ms: Optional[int] = None,
    ):
        """Record a typed procedural correction without an LLM extraction call."""
        record = self.corrections.observe(
            session_id=session_id,
            slot=slot,
            value=value,
            entity_id=entity_id,
            modality=modality,
            domain=domain,
            correction=correction,
            temporary=temporary,
            ttl_ms=ttl_ms,
            event_id=event_id,
            created_at_ms=created_at_ms,
        )
        self._persist_corrections()
        return record

    def forget_procedure(self, event_id: str) -> bool:
        """Withdraw a procedural source and persist the new active view."""
        changed = self.corrections.revoke(event_id)
        if changed:
            self._persist_corrections()
        return changed

    def _load_corrections(self) -> None:
        if self._corrections_path is None or not self._corrections_path.exists():
            return
        payload = json.loads(self._corrections_path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("procedural snapshot must be a JSON list")
        self.corrections.load_events(payload)

    def _persist_corrections(self) -> None:
        if self._corrections_path is None:
            return
        self._corrections_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._corrections_path.with_suffix(
            self._corrections_path.suffix + ".tmp"
        )
        temporary.write_text(
            json.dumps(
                self.corrections.export_events(),
                ensure_ascii=False,
                indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self._corrections_path)

    def _record_procedure_event(
        self,
        content: str,
        *,
        event_id: str,
        session_id: str,
        entity_id: str,
        modality: Modality,
        domain: str,
    ) -> None:
        """Recognize only explicit correction markers on the zero-LLM path."""
        low = content.casefold()
        markers = (
            "改成", "改用", "更正", "不要再", "不再", "以后都",
            "switch to", "from now on", "no longer", "correction",
        )
        if not any(marker in low for marker in markers):
            if not ("use " in low and " instead" in low):
                return
        if "format" in low or "格式" in low or "style" in low or "风格" in low:
            slot = "output_style"
        elif "architect" in low or "架构" in low or "framework" in low:
            slot = "architecture"
        elif "test" in low or "测试" in low:
            slot = "testing"
        else:
            slot = "procedure"
        self.corrections.observe(
            session_id=session_id,
            slot=slot,
            value=content.strip(),
            entity_id=entity_id,
            modality=modality,
            domain=domain,
            correction=True,
            event_id=event_id,
        )
        self._persist_corrections()

    # ------------------------------------------------------------------
    # Lifecycle: Zero-Ripple Unlearning & Cross-Generation Model Migration
    # ------------------------------------------------------------------

    def propose_unlearning(
        self,
        topic: str,
        *,
        related_terms: Optional[Sequence[str]] = None,
    ) -> List[UnlearningCandidate]:
        return self.unlearner.propose(topic, related_terms=related_terms)

    def execute_unlearning(
        self,
        topic: str,
        approved_candidates: Sequence[UnlearningCandidate],
    ) -> UnlearningReport:
        report = self.unlearner.execute(topic, approved_candidates)
        changed = any(
            self.corrections.revoke(event_id)
            for event_id in report.shredded_event_ids
        )
        if changed:
            self._persist_corrections()
        return report

    def migrate_base_model(self, new_base_model_version: str) -> int:
        """Migrate all KV pages to a new base LLM version with zero amnesia."""
        return self.pager.migrate_base_model(new_base_model_version)

    def stats(self) -> Dict[str, object]:
        return {
            "base_model_version": self.pager.base_model_version,
            "l1_entries": len(self.pager.get_l1_entries()),
            "l1_tokens": self.pager.l1_token_usage(),
            "l1_token_budget": self.pager.l1_token_budget,
            "l2_entries": len(self.pager.get_l2_entries()),
            "l1_evictions": self.pager.eviction_count,
            "tentative_hypotheses": len(self.consolidator.list_tentative()),
            "exact_facts": len(self.symbolic.list_active()),
            "ledger_active_events": self.ledger.count(include_shredded=False),
            "ledger_total_events": self.ledger.count(include_shredded=True),
            "kv_compilations": self.pager.kv_compilations,
        }

    def close(self) -> None:
        self.ledger.close()
