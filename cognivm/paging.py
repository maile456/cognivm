"""Virtual Memory Paging Engine & Prefix KV-Cache Page Manager.

Manages cognitive memory like an Operating System manages Virtual Memory:
- L1 Core Resident Profile: Strictly capped (default <= 2,000 tokens) pinned
  prefix containing high-priority cross-domain constraints. Automatically
  evicts stale/low-priority entries to L2 via LRU + priority scoring.
- L2 Paged Constraint Blocks: Partitioned by (entity_id, impact_tag). Loaded
  on-demand on Hot-Path "page faults" triggered by Action-Constraint routing.
- Disposable Prefix KV-Cache Pages: Bound to `base_model_version`. Upgrading
  the base LLM simply triggers a fast (~50ms-class) Prefill rebuild from the
  model-agnostic cognitive pages — zero weight lock-in, zero amnesia.
"""

from __future__ import annotations

import hashlib
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

from .types import (
    CognitiveEntry,
    CompiledKVPage,
    EpistemicStatus,
    MemoryTier,
    Modality,
    ScopeHeader,
    new_id,
)


class VirtualMemoryPager:
    """Two-tier (L1 Core + L2 Paged) cognitive virtual memory & KV prefix manager."""

    def __init__(
        self,
        *,
        base_model_version: str = "gemini-4-v1",
        l1_token_budget: int = 2000,
    ) -> None:
        self.base_model_version = base_model_version
        self.l1_token_budget = l1_token_budget

        # Canonical model-agnostic cognitive entries
        self._l1_entries: Dict[str, CognitiveEntry] = {}
        self._l2_entries: Dict[str, CognitiveEntry] = {}

        # Action-Constraint inverted index: (entity_id, impact_tag) -> set(entry_id)
        self._l2_index: Dict[Tuple[str, str], Set[str]] = {}

        # Disposable compiled Prefix KV-Cache pages keyed by page_id
        self._kv_pages: Dict[str, CompiledKVPage] = {}

        # Telemetry
        self.eviction_count: int = 0
        self.kv_compilations: int = 0

    # ------------------------------------------------------------------
    # Entry insertion & L1 budget enforcement (Virtual Memory Eviction)
    # ------------------------------------------------------------------

    def upsert_entry(
        self,
        entry: CognitiveEntry,
        *,
        target_tier: MemoryTier = MemoryTier.L2_PAGED,
    ) -> MemoryTier:
        """Insert or update a confirmed cognitive entry into L1 or L2."""
        if entry.status != EpistemicStatus.CONFIRMED:
            raise ValueError("Only CONFIRMED entries may be mounted in L1/L2 memory pages.")

        if target_tier == MemoryTier.L1_CORE and entry.scope.entity_id == "user:self":
            self._remove_from_l2(entry.entry_id)
            self._l1_entries[entry.entry_id] = entry
            self._enforce_l1_budget()
            self._mark_page_dirty("l1_core::user:self")
            return MemoryTier.L1_CORE if entry.entry_id in self._l1_entries else MemoryTier.L2_PAGED

        if self._l1_entries.pop(entry.entry_id, None) is not None:
            self._mark_page_dirty("l1_core::user:self")
        self._mount_to_l2(entry)
        return MemoryTier.L2_PAGED

    def _mount_to_l2(self, entry: CognitiveEntry) -> None:
        self._remove_from_l2(entry.entry_id)
        self._l2_entries[entry.entry_id] = entry
        for tag in entry.impact_tags:
            key = (entry.scope.entity_id, tag)
            self._l2_index.setdefault(key, set()).add(entry.entry_id)
            self._mark_page_dirty(self._l2_page_id(entry.scope.entity_id, tag))

    def _remove_from_l2(self, entry_id: str) -> List[str]:
        dirty_pages: List[str] = []
        existing = self._l2_entries.pop(entry_id, None)
        if not existing:
            return dirty_pages
        for tag in existing.impact_tags:
            key = (existing.scope.entity_id, tag)
            bucket = self._l2_index.get(key)
            if bucket and entry_id in bucket:
                bucket.discard(entry_id)
                pid = self._l2_page_id(existing.scope.entity_id, tag)
                self._mark_page_dirty(pid)
                dirty_pages.append(pid)
                if not bucket:
                    self._l2_index.pop(key, None)
        return dirty_pages

    def _enforce_l1_budget(self) -> None:
        """Evict lowest-utility entries from L1 Core to L2 Paged when over budget."""
        while self.l1_token_usage() > self.l1_token_budget and len(self._l1_entries) > 1:
            # Score = priority * (1 + log-like reinforcement) with LRU tie-breaker
            victim = min(
                self._l1_entries.values(),
                key=lambda e: (e.priority * (1.0 + 0.25 * e.reinforcement_count), e.last_accessed_ms),
            )
            self._l1_entries.pop(victim.entry_id, None)
            self._mount_to_l2(victim)
            self.eviction_count += 1

    def l1_token_usage(self) -> int:
        return sum(e.token_count for e in self._l1_entries.values())

    # ------------------------------------------------------------------
    # Prefix KV-Cache Compilation & Hot-Path Page Fetching
    # ------------------------------------------------------------------

    @staticmethod
    def _l2_page_id(entity_id: str, impact_tag: str) -> str:
        return f"l2_page::{entity_id}::{impact_tag}"

    def _mark_page_dirty(self, page_id: str) -> None:
        page = self._kv_pages.get(page_id)
        if page:
            page.dirty = True

    def _compile_page(
        self,
        page_id: str,
        tier: MemoryTier,
        entries: List[CognitiveEntry],
        header: str,
        *,
        cache: bool = True,
    ) -> CompiledKVPage:
        """Compile a deterministic, model-version-tagged Prefix KV Page."""
        now = int(time.time() * 1000)
        sorted_entries = sorted(entries, key=lambda e: (-e.priority, e.created_at_ms))
        lines = [header]
        for e in sorted_entries:
            tags_str = ",".join(e.impact_tags)
            lines.append(
                f"- [entity={e.scope.entity_id} | modality={e.scope.modality.value} | impacts={tags_str}] {e.content}"
            )
        rendered = "\n".join(lines) if sorted_entries else ""
        token_count = sum(e.token_count for e in sorted_entries)
        digest_input = f"{self.base_model_version}|{page_id}|{rendered}".encode("utf-8")
        prefix_hash = hashlib.sha256(digest_input).hexdigest()[:16]

        page = CompiledKVPage(
            page_id=page_id,
            tier=tier,
            base_model_version=self.base_model_version,
            prefix_hash=prefix_hash,
            token_count=token_count,
            rendered_text=rendered,
            entry_ids=[e.entry_id for e in sorted_entries],
            compiled_at_ms=now,
            dirty=False,
        )
        if cache:
            self._kv_pages[page_id] = page
            self.kv_compilations += 1
        return page

    def allowed_view(
        self, page: CompiledKVPage, allowed: Optional[Callable[[str], bool]] = None,
        *, scope: Optional[ScopeHeader] = None,
    ) -> Optional[CompiledKVPage]:
        """Rebuild from authorized entries, never from individual lines of user text."""
        entries = self._l1_entries if page.tier == MemoryTier.L1_CORE else self._l2_entries
        visible = [
            entry for key in page.entry_ids
            if (entry := entries.get(key))
            and (scope is None or scope.matches(entry.scope))
            and (allowed is None or all(map(allowed, entry.source_event_ids)))
        ]
        if not visible:
            return None
        if len(visible) == len(page.entry_ids):
            return page
        return self._compile_page(
            page.page_id, page.tier, visible, page.rendered_text.partition("\n")[0], cache=False,
        )

    def source_ids(self, pages: List[Optional[CompiledKVPage]]) -> Set[str]:
        sources: Set[str] = set()
        for page in pages:
            if page is not None:
                entries = self._l1_entries if page.tier == MemoryTier.L1_CORE else self._l2_entries
                for key in page.entry_ids:
                    if key in entries:
                        sources.update(entries[key].source_event_ids)
        return sources

    def fetch_pages(
        self,
        *,
        entity_id: str,
        modality: Modality,
        impact_tags: List[str],
        domain: str = "general",
    ) -> Tuple[Optional[CompiledKVPage], List[CompiledKVPage], int, int]:
        """Hot-Path virtual memory fetch with hard Entity/Modality isolation.

        Returns: (l1_core_page, l2_paged_blocks, kv_hits, kv_misses)
        """
        now = int(time.time() * 1000)
        scope = ScopeHeader(entity_id, modality, domain)
        kv_hits = 0
        kv_misses = 0

        # 1. Hard Scope Isolation: Never inject user:self L1 personal constraints
        # into fictional stories or third-party delegations (e.g., girlfriend's trip).
        l1_page: Optional[CompiledKVPage] = None
        if entity_id == "user:self" and modality in (Modality.REAL, Modality.HYPOTHETICAL):
            pid = "l1_core::user:self"
            cached = self._kv_pages.get(pid)
            if (
                cached
                and not cached.dirty
                and cached.base_model_version == self.base_model_version
            ):
                l1_page = cached
                kv_hits += 1
            else:
                active = list(self._l1_entries.values())
                l1_page = self._compile_page(
                    pid,
                    MemoryTier.L1_CORE,
                    active,
                    "[L1 CORE RESIDENT PROFILE — HARD CONSTRAINTS & PREFERENCES]",
                )
                kv_misses += 1
            # A cached page is a candidate set, not authorization. Keep the
            # filtered view request-local even when all policies are public.
            l1_page = self.allowed_view(l1_page, scope=scope)
            if l1_page:
                for eid in l1_page.entry_ids:
                    self._l1_entries[eid].last_accessed_ms = now

        # 2. L2 On-Demand Page Faults via Action-Constraint Index
        l2_pages: List[CompiledKVPage] = []
        if modality != Modality.FICTIONAL:
            seen_pages: Set[str] = set()
            for tag in impact_tags:
                key = (entity_id, tag)
                entry_ids = self._l2_index.get(key)
                if not entry_ids:
                    continue
                pid = self._l2_page_id(entity_id, tag)
                if pid in seen_pages:
                    continue
                seen_pages.add(pid)

                cached = self._kv_pages.get(pid)
                if (
                    cached
                    and not cached.dirty
                    and cached.base_model_version == self.base_model_version
                ):
                    page = cached
                    kv_hits += 1
                else:
                    entries = [
                        self._l2_entries[eid]
                        for eid in entry_ids
                        if eid in self._l2_entries
                    ]
                    page = self._compile_page(
                        pid,
                        MemoryTier.L2_PAGED,
                        entries,
                        f"[L2 COGNITIVE PAGE — entity={entity_id} | impact={tag}]",
                    )
                    kv_misses += 1
                view = self.allowed_view(page, scope=scope)
                if view:
                    l2_pages.append(view)
                    for eid in view.entry_ids:
                        self._l2_entries[eid].last_accessed_ms = now

        return l1_page, l2_pages, kv_hits, kv_misses

    # ------------------------------------------------------------------
    # Removal, Inspection, and Cross-Generation Model Migration
    # ------------------------------------------------------------------

    def remove_entry(self, entry_id: str) -> List[str]:
        """Remove an entry from L1 or L2 and immediately dirty affected KV pages."""
        affected: List[str] = []
        if entry_id in self._l1_entries:
            self._l1_entries.pop(entry_id)
            self._mark_page_dirty("l1_core::user:self")
            affected.append("l1_core::user:self")
        affected.extend(self._remove_from_l2(entry_id))
        return affected

    def recompile_dirty_pages(self) -> List[str]:
        """Atomically re-prefill all dirty KV pages."""
        recompiled: List[str] = []
        for pid, page in list(self._kv_pages.items()):
            if not page.dirty:
                continue
            if page.tier == MemoryTier.L1_CORE:
                self._compile_page(
                    pid,
                    MemoryTier.L1_CORE,
                    list(self._l1_entries.values()),
                    "[L1 CORE RESIDENT PROFILE — HARD CONSTRAINTS & PREFERENCES]",
                )
                recompiled.append(pid)
            else:
                parts = pid.split("::")
                if len(parts) == 3:
                    _, entity_id, tag = parts
                    ids = self._l2_index.get((entity_id, tag), set())
                    entries = [self._l2_entries[eid] for eid in ids if eid in self._l2_entries]
                    self._compile_page(
                        pid,
                        MemoryTier.L2_PAGED,
                        entries,
                        f"[L2 COGNITIVE PAGE — entity={entity_id} | impact={tag}]",
                    )
                    recompiled.append(pid)
        return recompiled

    def migrate_base_model(self, new_base_model_version: str) -> int:
        """Cross-generation model upgrade: invalidate old KV caches and rebuild."""
        self.base_model_version = new_base_model_version
        for page in self._kv_pages.values():
            page.dirty = True
        recompiled = self.recompile_dirty_pages()
        # Ensure L1 Core is warmed immediately if entries exist
        if self._l1_entries and "l1_core::user:self" not in self._kv_pages:
            self._compile_page(
                "l1_core::user:self",
                MemoryTier.L1_CORE,
                list(self._l1_entries.values()),
                "[L1 CORE RESIDENT PROFILE — HARD CONSTRAINTS & PREFERENCES]",
            )
            recompiled.append("l1_core::user:self")
        return len(recompiled)

    def all_entries(self) -> List[CognitiveEntry]:
        return list(self._l1_entries.values()) + list(self._l2_entries.values())

    def get_l1_entries(self) -> List[CognitiveEntry]:
        return list(self._l1_entries.values())

    def get_l2_entries(self) -> List[CognitiveEntry]:
        return list(self._l2_entries.values())
