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

import time
from dataclasses import replace
from typing import Dict, List, Optional, Sequence, Tuple

from .action_index import DefaultImpactAnalyzer, ImpactAnalyzer
from .consolidation import GroundedConsolidator
from .ledger import ImmutableColdLedger
from .paging import VirtualMemoryPager
from .preferences import PreferenceMemory
from .privacy import (
    EffectiveScopePolicy, ExposureContext, OnDevicePrivacyDetector, PrivacyAssessment, PrivacyLevel,
    _policy_from_level,
)
from .correction_memory import CorrectionRegister, procedure_slot
from .selection import select_memories
from .versions import is_change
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
        self.detector = OnDevicePrivacyDetector()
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
        self.ledger = ImmutableColdLedger(db_path=db_path)
        try:
            self._version = self.ledger.data_version()
            self._restore()
        except BaseException:
            self.ledger.close()
            raise

    def _restore(self) -> None:
        self.unlearner = ZeroRippleUnlearner(
            ledger=self.ledger,
            symbolic=self.symbolic,
            pager=self.pager,
            consolidator=self.consolidator,
        )
        self.purge_expired()
        self._load_corrections()
        for event, metadata in self.ledger.replay_entries():
            if metadata.get("kind") == "fact":
                size = metadata["key_length"]
                self.symbolic.put(
                    key=event.content[:size], value=event.content[size+2:],
                    category=event.scope.domain, entity_id=event.scope.entity_id,
                    source_event_id=event.event_id,
                )
            else:
                # Exact facts carry only one source ID. A multi-source promotion
                # cannot safely be reduced to one policy during replay.
                if len(metadata.get("source_event_ids", ())) <= 1:
                    self._project_source(event)
                self._mount_event(event, metadata, replay=True)

    def _mount_event(self, event: MemoryEvent, metadata: dict, *, replay=False) -> tuple[CognitiveEntry, MemoryTier]:
        if not replay and is_change(event.content):
            self._prune_versions()
        entry = CognitiveEntry(
            entry_id=metadata["entry_id"],
            content=event.content.strip(),
            scope=event.scope,
            impact_tags=event.impact_tags,
            status=EpistemicStatus.CONFIRMED,
            source_event_ids=metadata.get("source_event_ids", [event.event_id]),
            reinforcement_count=metadata.get("reinforcement_count", 1),
            priority=metadata["priority"],
            created_at_ms=metadata.get("created_at_ms", event.created_at_ms),
        )
        tier = MemoryTier.L1_CORE if metadata["hard"] else MemoryTier.L2_PAGED
        return entry, self.pager.upsert_entry(entry, target_tier=tier)

    def _assess(self, content: str, assessment: Optional[PrivacyAssessment]) -> PrivacyAssessment:
        # External assessments may impose stricter restrictions, never bypass a red line.
        floor = self.detector.detect(content, use_local_7b=False)
        if assessment is None or assessment.level.value < floor.level.value:
            return floor
        _, minimum, _ = _policy_from_level(assessment.level)
        return replace(
            assessment,
            recommended_policy=minimum.intersect(assessment.recommended_policy),
        )

    @staticmethod
    def _write_denial(a: PrivacyAssessment, consent: bool) -> Optional[str]:
        if a.level == PrivacyLevel.S4_CRITICAL_FORBIDDEN:
            return "blocked_s4_privacy"
        if a.level == PrivacyLevel.S3_HIGH and consent is not True:
            return "requires_explicit_opt_in"
        return None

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
        assessment: Optional[PrivacyAssessment] = None,
        explicit_opt_in: Optional[bool] = None,
        parent_event_ids: Sequence[str] = (),
        policy: Optional[EffectiveScopePolicy] = None,
    ) -> Dict[str, object]:
        """Write through the privacy gate. Re-submit S3 only after user approval.

        A legacy, trusted direct SDK call with immediate_confirm=True counts as
        explicit approval when neither an assessment nor explicit_opt_in is supplied.
        Agent integrations must pass explicit_opt_in=False until a human approves.
        """
        approved = explicit_opt_in is True or (
            explicit_opt_in is None and assessment is None and immediate_confirm is True
            and trust_tier == TrustTier.USER_DIRECT
        )
        a = self._assess(content, assessment)
        denial = self._write_denial(a, approved)
        if denial:
            return {"routed_to": denial, "event": None, "cognitive_entry": None,
                    "stored": False, "privacy_level": a.level.value, "user_notice": a.user_notice}
        effective = a.recommended_policy
        if policy is not None:
            effective = effective.intersect(policy)
        if a.level in (PrivacyLevel.S2_MEDIUM, PrivacyLevel.S3_HIGH) and domain != "general":
            effective = effective.intersect(EffectiveScopePolicy(allowed_domains=[domain]))
        tags = list(impact_tags) if impact_tags else self.analyzer.extract_impact_tags(content)
        scope = ScopeHeader(entity_id=entity_id, modality=modality, domain=domain)

        # 1. Soft-Taint Isolation: External untrusted inputs go ONLY to Workspace Scratchpad
        if trust_tier == TrustTier.UNTRUSTED_WEB:
            if parent_event_ids or a.level == PrivacyLevel.S2_MEDIUM:
                return {"routed_to": "restricted_scratchpad", "event": None,
                        "cognitive_entry": None, "stored": False}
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
                parent_event_ids=parent_event_ids,
                policy=effective,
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
        if session_id.startswith("desk-") and initial_status != EpistemicStatus.CONFIRMED:
            raise ValueError("Desk sources require explicit confirmation")
        metadata = {"kind": "entry", "entry_id": new_id("cog"), "hard": hard_constraint,
                    "priority": max(priority, 2.0) if hard_constraint else priority}
        slot = procedure_slot(content) if initial_status == EpistemicStatus.CONFIRMED else None
        event = self.ledger.append(
            session_id=session_id,
            trust_tier=trust_tier,
            scope=scope,
            status=initial_status,
            content=content,
            impact_tags=tags,
            parent_event_ids=parent_event_ids,
            policy=effective,
            projection=metadata,
            procedure_slot=slot,
        )

        # Mount directly if hard_constraint / immediate_confirm, else stage as Tentative
        cognitive_entry: Optional[CognitiveEntry] = None
        mounted_tier: Optional[MemoryTier] = None
        exact_facts: List[ExactFact] = []

        if initial_status == EpistemicStatus.CONFIRMED:
            if session_id.startswith("desk-"):
                return {"routed_to": "desk", "event": event, "stored": True,
                        "privacy_level": a.level.value, "cognitive_entry": None, "exact_facts": []}
            exact_facts = self._project_source(event, slot)
            cognitive_entry, mounted_tier = self._mount_event(event, metadata)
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
            "stored": True,
            "privacy_level": a.level.value,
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
        assessment: Optional[PrivacyAssessment] = None,
        explicit_opt_in: bool = False,
        parent_event_ids: Sequence[str] = (),
    ) -> ExactFact:
        """Explicitly store a lossless exact symbolic fact."""
        a = self._assess(f"{key}: {value}", assessment)
        denial = self._write_denial(a, explicit_opt_in)
        if denial:
            raise PermissionError(denial)
        event = self.ledger.append(
            session_id=session_id,
            trust_tier=TrustTier.USER_DIRECT,
            scope=ScopeHeader(entity_id=entity_id, modality=Modality.REAL, domain=category),
            status=EpistemicStatus.CONFIRMED,
            content=f"{key}: {value}",
            impact_tags=[category],
            policy=a.recommended_policy,
            parent_event_ids=parent_event_ids,
            projection={"kind": "fact", "key_length": len(key)},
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
        """Persist promotion before mounting. Pending and negative votes are session-local."""
        promoted = self.consolidator.record_feedback(
            entry_id, positive=positive, explicit_confirm=explicit_confirm,
            before_promote=lambda candidate: self.ledger.confirm_entry(
                candidate, hard=promote_to_l1, procedure_slot=procedure_slot(candidate.content),
            ),
        )
        if promoted:
            if len(promoted.source_event_ids) == 1:
                source = self.ledger.get(promoted.source_event_ids[0])
                if source and not source.shredded:
                    self._project_source(source, procedure_slot(source.content))
            if is_change(promoted.content):
                self._prune_versions()
            tier = MemoryTier.L1_CORE if promote_to_l1 else MemoryTier.L2_PAGED
            self.pager.upsert_entry(promoted, target_tier=tier)
        return promoted

    # ------------------------------------------------------------------
    # Read Path (Hot Path: Scope Isolation + Action-Constraint Paging + Exact Store)
    # ------------------------------------------------------------------

    def _prune_versions(self) -> None:
        retired = self.ledger.retired_ids()
        for entry in self.pager.all_entries():
            if not retired.isdisjoint(entry.source_event_ids):
                self.pager.remove_entry(entry.entry_id)

    def _refresh_projections(self) -> None:
        """Detect commits on other connections without discarding local pending votes."""
        version = self.ledger.data_version()
        if version != self._version:
            for entry in self.pager.all_entries():
                self.pager.remove_entry(entry.entry_id)
            self.symbolic = ExactSymbolicStore()
            self.corrections = CorrectionRegister(support_threshold=2)
            self._restore()
            self._version = version

    def recall(
        self,
        query: str,
        *,
        entity_override: Optional[str] = None,
        modality_override: Optional[Modality] = None,
        domain_override: Optional[str] = None,
        now_ms: Optional[int] = None,
        exposure_context: ExposureContext | str = ExposureContext.PRIVATE_SOLO,
        include_desk: bool = True,
    ) -> RecallBundle:
        """Execute Hot-Path Virtual Memory recall."""
        t0 = time.perf_counter()
        context = ExposureContext(exposure_context)
        now = int(time.time() * 1000) if now_ms is None else now_ms
        self._refresh_projections()
        self.purge_expired(now)

        detected_entity, detected_modality = self.analyzer.analyze_query_scope(query)
        entity = entity_override or detected_entity
        modality = modality_override or detected_modality
        domain = domain_override or "general"
        impact_tags = self.analyzer.extract_impact_tags(query)

        l1_page, l2_pages, kv_hits, kv_misses = self.pager.fetch_pages(
            entity_id=entity,
            modality=modality,
            impact_tags=impact_tags,
            domain=domain,
        )

        # Query Exact Symbolic Store only in non-fictional modalities
        exact_facts = (
            []
            if modality == Modality.FICTIONAL
            else self.symbolic.query(query, scope=ScopeHeader(entity, modality, domain))
        )
        procedure_records = self.corrections.recall(
            query,
            entity_id=entity,
            modality=modality,
            domain=domain,
            now_ms=now_ms,
        )
        sources = set(self.pager.source_ids([l1_page, *l2_pages]))
        sources.update(f.source_event_id for f in exact_facts)
        sources.update(eid for r in procedure_records for eid in r.source_event_ids)
        policies = self.ledger.policies(list(sources), current_only=True, now_ms=now)
        visible = {
            eid for eid, policy in policies.items()
            if policy.allows_exposure(context, domain, now_ms=now)
        }
        if visible != sources:
            allowed = visible.__contains__
            if l1_page is not None:
                l1_page = self.pager.allowed_view(l1_page, allowed)
            l2_pages = [view for page in l2_pages if (view := self.pager.allowed_view(page, allowed))]
            exact_facts = [f for f in exact_facts if allowed(f.source_event_id)]
            procedure_records = [r for r in procedure_records if all(map(allowed, r.source_event_ids))]

        desk = []
        if include_desk and entity == "user:self" and modality == Modality.REAL:
            desk = select_memories(self.ledger, query, domain, context, clock=now)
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
            desk_memories=desk,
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
        explicit_opt_in: bool = False,
    ):
        """Record a typed procedural correction without an LLM extraction call."""
        assessment = self.detector.detect(f"{slot}: {value}", use_local_7b=False)
        denial = self._write_denial(assessment, explicit_opt_in)
        if denial:
            raise PermissionError(denial)
        if event_id is None:
            event_id = new_id("corr")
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
        try:
            self._persist_corrections(event_id, policy=assessment.recommended_policy)
        except Exception:
            self.corrections.revoke(event_id)
            raise
        return record

    def forget_procedure(self, event_id: str) -> bool:
        """Withdraw a procedural source and persist the new active view."""
        changed = self.corrections.revoke(event_id)
        if changed:
            self.ledger.revoke_procedural_event(event_id)
        return changed

    def _load_corrections(self) -> None:
        payload = self.ledger.list_procedural_events()
        if payload:
            self.corrections.load_events(payload)

    def _persist_corrections(self, event_id: str, *, policy: Optional[EffectiveScopePolicy] = None) -> None:
        event = next(
            (item for item in self.corrections.export_events()
             if item["event_id"] == event_id),
            None,
        )
        if event is not None:
            self.ledger.save_procedural_event(event, policy=policy)

    def _project_source(self, event: MemoryEvent, slot: Optional[str] = None) -> List[ExactFact]:
        """Publish single-source projections only after durable confirmation.

        On restore the procedure stream is already loaded in confirmation order.
        Desk records have their own consent-aware view, never a second SDK copy.
        """
        if event.status != EpistemicStatus.CONFIRMED or event.session_id.startswith("desk-"):
            return []
        scope = event.scope
        if slot:
            self.corrections.observe(
                session_id=event.session_id, slot=slot, value=event.content.strip(),
                entity_id=scope.entity_id, modality=scope.modality, domain=scope.domain,
                correction=True, event_id=event.event_id, created_at_ms=event.created_at_ms,
            )
        return self.symbolic.auto_extract(
            event.content, scope.entity_id, event.event_id,
            modality=scope.modality, domain=scope.domain,
        )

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
        started = time.perf_counter()
        report = self.unlearner.execute(topic, approved_candidates)
        affected = sorted(set(report.shredded_event_ids + report.revoked_procedure_ids))
        for event_id in affected:
            self.corrections.revoke(event_id)
        report.residual_event_ids = self.probe_events(affected)
        report.elapsed_ms = (time.perf_counter() - started) * 1000
        return report

    def forget_events(self, event_ids: Sequence[str]) -> UnlearningReport:
        """Forget specific sources and their registered descendants, without fuzzy matching."""
        return self.execute_unlearning("event_ids", [
            UnlearningCandidate("ledger_event", eid, "", "explicit_id", 1.0)
            for eid in event_ids
        ])

    def purge_expired(self, now_ms: Optional[int] = None) -> Optional[UnlearningReport]:
        """Enforce leases on startup and recall. A scheduler may call this while idle."""
        now = int(time.time() * 1000) if now_ms is None else now_ms
        expired = self.ledger.expired_ids(now)
        return self.forget_events(expired) if expired else None

    def probe_events(self, event_ids: Sequence[str]) -> List[str]:
        """Probe logical source IDs in the live stores. Does not certify disk sanitization."""
        if not event_ids:
            return []
        targets = set(event_ids)
        seen = {e.event_id for e in self.corrections.events()}
        seen.update(f.source_event_id for f in self.symbolic.list_active())
        for entry in self.pager.all_entries() + self.consolidator.list_tentative():
            seen.update(entry.source_event_ids)
        seen.update(self.ledger.policies(list(targets)))
        seen.update(row["event_id"] for row in self.ledger.list_procedural_events(include_revoked=True)
                    if row["value"] or not row["revoked"])
        for eid in targets:
            event = self.ledger.get(eid)
            if event is not None and not event.shredded:
                seen.add(eid)
        return sorted(targets & seen)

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
