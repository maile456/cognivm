"""Review lexical matches, then cascade erasure through registered source IDs."""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional, Sequence, Set

from .consolidation import GroundedConsolidator
from .ledger import ImmutableColdLedger
from .paging import VirtualMemoryPager
from .symbolic import ExactSymbolicStore
from .types import UnlearningCandidate, UnlearningReport


def _tokenize(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", text.lower()))


class ZeroRippleUnlearner:
    """Auditable two-phase (Propose -> Execute) Zero-Ripple Unlearning engine."""

    def __init__(
        self,
        ledger: ImmutableColdLedger,
        symbolic: ExactSymbolicStore,
        pager: VirtualMemoryPager,
        consolidator: GroundedConsolidator,
    ) -> None:
        self._ledger = ledger
        self._symbolic = symbolic
        self._pager = pager
        self._consolidator = consolidator

    def propose(
        self,
        topic: str,
        *,
        related_terms: Optional[Sequence[str]] = None,
    ) -> List[UnlearningCandidate]:
        """Scan all readable memory layers and surface direct + indirect ripple candidates."""
        topic_lower = topic.strip().lower()
        if not topic_lower:
            raise ValueError("Erasure requires a non-empty topic")
        topic_tokens = _tokenize(topic)
        ripple_terms = [t.strip().lower() for t in (related_terms or []) if t.strip()]

        candidates: List[UnlearningCandidate] = []
        direct_event_ids: Set[str] = set()

        # 1. Scan Ledger events for direct mentions to discover co-occurring ripple sessions
        all_events = self._ledger.list_events(include_shredded=False)
        for ev in all_events:
            text_l = ev.content.lower()
            if topic_lower in text_l or (topic_tokens and topic_tokens <= _tokenize(ev.content)):
                direct_event_ids.add(ev.event_id)
                candidates.append(
                    UnlearningCandidate(
                        item_type="ledger_event",
                        item_id=ev.event_id,
                        snippet=ev.content[:120],
                        relation="direct_match",
                        confidence=1.0,
                    )
                )

        # 2. Scan Cognitive Pages (L1 + L2 + Tentative) for direct AND indirect ripples
        all_cog = self._pager.all_entries() + self._consolidator.list_tentative()
        for entry in all_cog:
            text_l = entry.content.lower()
            is_direct = (
                topic_lower in text_l
                or any(eid in direct_event_ids for eid in entry.source_event_ids)
            )
            if is_direct:
                candidates.append(
                    UnlearningCandidate(
                        item_type="cognitive_entry",
                        item_id=entry.entry_id,
                        snippet=entry.content[:120],
                        relation="direct_match",
                        confidence=1.0,
                    )
                )
                continue

            # Indirect ripple check: explicit related terms or shared session provenance
            has_ripple_term = any(rt in text_l for rt in ripple_terms)
            if has_ripple_term:
                candidates.append(
                    UnlearningCandidate(
                        item_type="cognitive_entry",
                        item_id=entry.entry_id,
                        snippet=entry.content[:120],
                        relation="indirect_ripple",
                        confidence=0.85,
                    )
                )

        # 3. Scan Exact Symbolic Store
        for fact in self._symbolic.list_active():
            combined = f"{fact.key} {fact.value}".lower()
            if topic_lower in combined or fact.source_event_id in direct_event_ids:
                candidates.append(
                    UnlearningCandidate(
                        item_type="exact_fact",
                        item_id=fact.fact_id,
                        snippet=f"{fact.key}: {fact.value}",
                        relation="direct_match",
                        confidence=1.0,
                    )
                )
            elif any(rt in combined for rt in ripple_terms):
                candidates.append(
                    UnlearningCandidate(
                        item_type="exact_fact",
                        item_id=fact.fact_id,
                        snippet=f"{fact.key}: {fact.value}",
                        relation="indirect_ripple",
                        confidence=0.80,
                    )
                )

        # 4. Also check Ledger for indirect ripple events matching related_terms
        if ripple_terms:
            for ev in all_events:
                if ev.event_id in direct_event_ids:
                    continue
                text_l = ev.content.lower()
                if any(rt in text_l for rt in ripple_terms):
                    candidates.append(
                        UnlearningCandidate(
                            item_type="ledger_event",
                            item_id=ev.event_id,
                            snippet=ev.content[:120],
                            relation="indirect_ripple",
                            confidence=0.80,
                        )
                    )

        roots = {c.item_id for c in candidates if c.item_type == "ledger_event"}
        for row in self._ledger.list_procedural_events():
            text = (row["slot"] + " " + row["value"]).lower()
            if row["event_id"] not in roots and (
                topic_lower in text or any(rt in text for rt in ripple_terms)
            ):
                candidates.append(UnlearningCandidate(
                    "procedure", row["event_id"], "", "procedure_match", 1.0
                ))
                roots.add(row["event_id"])
        for eid in self._ledger.descendants(sorted(roots)):
            event = self._ledger.get(eid)
            if event and not event.shredded:
                candidates.append(UnlearningCandidate("ledger_event", eid, "", "descendant", 1.0))
        return candidates

    def execute(
        self,
        topic: str,
        approved_candidates: Sequence[UnlearningCandidate],
    ) -> UnlearningReport:
        """Execute irreversible Crypto-Shredding, page pruning, and atomic KV rebuild."""
        t0 = time.perf_counter()
        targets = {c.item_id for c in approved_candidates if c.item_type in ("ledger_event", "procedure")}
        selected_entries = {c.item_id for c in approved_candidates if c.item_type == "cognitive_entry"}
        selected_facts = {c.item_id for c in approved_candidates if c.item_type == "exact_fact"}
        entries = self._pager.all_entries() + self._consolidator.list_tentative()
        facts = self._symbolic.list_active()
        for entry in entries:
            if entry.entry_id in selected_entries:
                targets.update(entry.source_event_ids)
        targets.update(f.source_event_id for f in facts if f.fact_id in selected_facts)
        shredded_events, procedures = self._ledger.shred_tree(sorted(targets))
        targets.update(shredded_events)
        removed_entries: List[str] = []
        removed_facts: List[str] = []

        for entry in entries:
            if entry.entry_id in selected_entries or targets.intersection(entry.source_event_ids):
                self._pager.remove_entry(entry.entry_id)
                self._consolidator.remove_hypothesis(entry.entry_id)
                removed_entries.append(entry.entry_id)
        for fact in facts:
            if fact.fact_id in selected_facts or fact.source_event_id in targets:
                if self._symbolic.retract(fact.fact_id):
                    removed_facts.append(fact.fact_id)

        # Atomic Prefill rebuild of all dirty KV pages
        recompiled_pages = self._pager.recompile_dirty_pages()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        return UnlearningReport(
            query_topic=topic,
            shredded_event_ids=shredded_events,
            removed_entry_ids=removed_entries,
            removed_fact_ids=removed_facts,
            recompiled_page_ids=recompiled_pages,
            elapsed_ms=elapsed_ms,
            revoked_procedure_ids=procedures,
        )
