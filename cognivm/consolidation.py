"""Grounded Delayed-Feedback Consolidation Engine.

Prevents confirmation-bias model collapse ("hallucinating permanent rules from
one-off misunderstandings"). Newly inferred preferences enter a `TENTATIVE`
hypothesis buffer and are only promoted to `CONFIRMED` L1/L2 Cognitive Pages
after receiving grounded external user feedback (adoption, repetition, or
explicit confirmation).
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Callable, Dict, List, Optional

from .types import CognitiveEntry, EpistemicStatus, MemoryTier, ScopeHeader, new_id


class GroundedConsolidator:
    """Manages Tentative hypotheses and Grounded Feedback promotion."""

    def __init__(self, confirmation_threshold: int = 2) -> None:
        self.confirmation_threshold = confirmation_threshold
        self._hypotheses: Dict[str, CognitiveEntry] = {}

    def propose_hypothesis(
        self,
        *,
        content: str,
        scope: ScopeHeader,
        impact_tags: List[str],
        source_event_id: str,
        priority: float = 1.0,
    ) -> CognitiveEntry:
        """Stage a tentative preference/constraint awaiting external validation."""
        # Deduplicate against existing tentative hypotheses in the same scope
        norm = content.strip().lower()
        for existing in self._hypotheses.values():
            if (
                existing.scope.entity_id == scope.entity_id
                and existing.scope.modality == scope.modality
                and existing.scope.domain == scope.domain
                and existing.content.strip().lower() == norm
            ):
                existing.reinforcement_count += 1
                existing.source_event_ids.append(source_event_id)
                existing.last_accessed_ms = int(time.time() * 1000)
                return existing

        entry = CognitiveEntry(
            entry_id=new_id("cog"),
            content=content.strip(),
            scope=scope,
            impact_tags=list(impact_tags),
            status=EpistemicStatus.TENTATIVE,
            source_event_ids=[source_event_id],
            reinforcement_count=1,
            priority=priority,
        )
        self._hypotheses[entry.entry_id] = entry
        return entry

    def record_feedback(
        self,
        entry_id: str,
        *,
        positive: bool = True,
        explicit_confirm: bool = False,
        before_promote: Callable[[CognitiveEntry], bool] | None = None,
    ) -> Optional[CognitiveEntry]:
        """Apply external grounded feedback. Returns promoted entry if Confirmed."""
        entry = self._hypotheses.get(entry_id)
        if not entry:
            return None

        if not positive:
            entry.status = EpistemicStatus.RETRACTED
            self._hypotheses.pop(entry_id, None)
            return None

        count = entry.reinforcement_count + 1
        promoted = explicit_confirm or count >= self.confirmation_threshold
        if promoted and before_promote is not None:
            # Persist first. A write exception leaves both the hypothesis and
            # its vote count untouched. A lost source invalidates the proposal.
            candidate = replace(entry, reinforcement_count=count)
            if not before_promote(candidate):
                entry.status = EpistemicStatus.RETRACTED
                self._hypotheses.pop(entry_id, None)
                return None
        entry.reinforcement_count = count
        entry.last_accessed_ms = int(time.time() * 1000)
        if promoted:
            entry.status = EpistemicStatus.CONFIRMED
            self._hypotheses.pop(entry_id, None)
            return entry

        return None

    def list_tentative(self) -> List[CognitiveEntry]:
        return list(self._hypotheses.values())

    def remove_hypothesis(self, entry_id: str) -> bool:
        return self._hypotheses.pop(entry_id, None) is not None
