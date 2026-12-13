"""Ordered project preferences with exact session retraction.

Inputs are externally approved observations, one namespace per instance.
A run must contain q distinct session IDs before replacing the previous
confirmed value. Values, keys and session IDs are opaque UTF-8 strings.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from threading import RLock
from typing import Iterable

Event = tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class Boundary:
    value: str
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Summary:
    first: Boundary
    last: Boundary
    uniform: bool
    answers: tuple[str | None, ...]


def leaf(session: str, value: str, cap: int) -> Summary:
    edge = Boundary(value, (session,))
    return Summary(edge, edge, True, (value,) + (None,) * (cap - 1))


def join(left: Summary | None, right: Summary | None) -> Summary | None:
    """Concatenation of two adjacent histories. None is the empty history."""
    if left is None:
        return right
    if right is None:
        return left
    cap = len(left.answers)
    if cap != len(right.answers):
        raise ValueError("mismatched threshold ranges")
    first, last = left.first, right.last
    bridge = None
    if left.last.value == right.first.value:
        sources = tuple(sorted(set(left.last.sources).union(right.first.sources))[:cap])
        bridge = Boundary(left.last.value, sources)
        if left.uniform:
            first = bridge
        if right.uniform:
            last = bridge
    answers = tuple(b if b is not None else
                    bridge.value if bridge and q <= len(bridge.sources) else a
                    for q, (a, b) in enumerate(zip(left.answers, right.answers), 1))
    return Summary(first, last, bridge is not None and left.uniform and right.uniform, answers)


class _History:
    """Level 0 contains leaves. A missing right sibling denotes empty history."""

    def __init__(self, leaves):
        self.levels = [leaves]
        self.live = len(leaves)
        while len(leaves) > 1:
            leaves = [join(leaves[i], leaves[i+1] if i+1 < len(leaves) else None)
                      for i in range(0, len(leaves), 2)]
            self.levels.append(leaves)

    def repair(self, indices):
        dirty = set(indices)
        count = 0
        for level, parents in enumerate(self.levels[1:]):
            below = self.levels[level]
            dirty = {i // 2 for i in dirty}
            for p in dirty:
                i = p * 2
                node = join(below[i], below[i+1] if i+1 < len(below) else None)
                if p == len(parents):
                    parents.append(node)
                else:
                    parents[p] = node
                count += 1
        return count

    def append(self, item):
        index = len(self.levels[0])
        if index == 1 << (len(self.levels) - 1):
            self.levels.append([])
        self.live += 1
        self.levels[0].append(item)
        self.repair([index])
        return index

    def drop(self, positions):
        for i in positions:
            self.levels[0][i] = None
        self.live -= len(positions)
        return self.repair(positions)

    def read(self, q):
        root = self.levels[-1][0]
        return root.answers[q-1] if root else None


def _valid(*parts):
    for part in parts:
        if not isinstance(part, str) or not part:
            raise ValueError("nonempty strings required")
        part.encode("utf-8")


class PreferenceMemory:
    """Exact in-memory consolidation. All API operations are serialized.

    The revocation set prevents delayed re-ingestion from a withdrawn
    session. It holds opaque IDs and no values. Use separate instances for
    different tenants and permission domains.
    """

    def __init__(self, events: Iterable[Event] = (), cap: int = 4):
        if type(cap) is not int or cap < 1:
            raise ValueError("a positive integer cap is required")
        self._cap = cap
        self._lock = RLock()
        self._revoked = set()
        self._sources = defaultdict(lambda: defaultdict(list))
        leaves = defaultdict(list)
        for source, key, value in events:
            _valid(source, key, value)
            self._sources[source][key].append(len(leaves[key]))
            leaves[key].append(leaf(source, value, cap))
        self._slots = {key: _History(items) for key, items in leaves.items()}
        self.last_repairs = 0

    def _check(self, threshold):
        if type(threshold) is not int or not 1 <= threshold <= self._cap:
            raise ValueError(f"threshold must be in 1..{self._cap}")

    def observe(self, session: str, key: str, value: str) -> None:
        _valid(session, key, value)
        with self._lock:
            if session in self._revoked:
                raise ValueError("session was revoked")
            if key not in self._slots:
                self._slots[key] = _History([])
            i = self._slots[key].append(leaf(session, value, self._cap))
            self._sources[session][key].append(i)

    def revoke(self, source: str) -> int:
        """Withdraw an entire session, including noncontiguous observations."""
        _valid(source)
        with self._lock:
            self._revoked.add(source)
            count = self.last_repairs = 0
            for key, indices in self._sources.pop(source, {}).items():
                history = self._slots[key]
                count += len(indices)
                self.last_repairs += history.drop(indices)
                if not history.live:
                    del self._slots[key]
            return count

    def forget_key(self, key: str) -> int:
        """Forget the entire history of one property. Future writes are allowed."""
        _valid(key)
        with self._lock:
            history = self._slots.pop(key, None)
            if not history:
                return 0
            sources = {x.first.sources[0] for x in history.levels[0] if x}
            for source in sources:
                del self._sources[source][key]
                if not self._sources[source]:
                    del self._sources[source]
            return history.live

    def read(self, key: str, threshold: int = 2) -> str | None:
        self._check(threshold)
        with self._lock:
            return self._slots[key].read(threshold) if key in self._slots else None

    def prefix(self, allowed: Iterable[str], threshold: int = 2) -> bytes:
        """Canonical JSON of confirmed, explicitly selected properties only."""
        self._check(threshold)
        if isinstance(allowed, str):
            raise TypeError("use a collection of keys")
        keys = set(allowed)
        _valid(*keys)
        with self._lock:
            current = {}
            for key in keys:
                if key in self._slots:
                    answer = self._slots[key].read(threshold)
                    if answer is not None:
                        current[key] = answer
            return json.dumps(current, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")).encode("utf-8")

    def compact(self) -> int:
        """Rebuild live leaves and the reverse index. Preserve revocation fences."""
        with self._lock:
            holes = sum(len(h.levels[0]) - h.live for h in self._slots.values())
            events = ((node.first.sources[0], key, node.first.value)
                      for key, h in self._slots.items() for node in h.levels[0] if node)
            other = PreferenceMemory(events, self._cap)
            self._slots = other._slots
            self._sources = other._sources
            return holes
