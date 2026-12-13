"""Exact comparison implementations for revoking whole sessions.

Each variant materializes every threshold at update time. Timed reads only
look up the materialized value. Events have shape (session, key, value) in
chronological order. Session IDs may recur in nonadjacent positions.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import heapify, heappop, heappush
import sqlite3

Event = tuple[str, str, str]


class _Answers:
    def __init__(self, cap: int):
        if type(cap) is not int or cap < 1:
            raise ValueError("cap must be a positive integer")
        self.cap = cap
        self._answers: dict[str, list[str | None]] = {}

    def read(self, key: str, threshold: int) -> str | None:
        if type(threshold) is not int or not 1 <= threshold <= self.cap:
            raise ValueError("threshold outside configured range")
        row = self._answers.get(key)
        return row[threshold - 1] if row else None


class Replay(_Answers):
    """Full chronological recomputation. Update each threshold as it is met."""

    def __init__(self, events: list[Event], cap: int):
        super().__init__(cap)
        self._events = list(events)
        self._rebuild()

    def _rebuild(self):
        self._answers.clear()
        last = {}
        support = {}
        for source, key, value in self._events:
            if key not in last:
                self._answers[key] = [None] * self.cap
            if last.get(key) != value:
                last[key] = value
                support[key] = set()
            seen = support[key]
            if len(seen) < self.cap and source not in seen:
                seen.add(source)
                self._answers[key][len(seen) - 1] = value

    def revoke(self, source: str) -> int:
        before = len(self._events)
        self._events = [e for e in self._events if e[0] != source]
        removed = before - len(self._events)
        if removed:
            self._rebuild()
        return removed


class Indexed(_Answers):
    """Recompute only changed keys, scanning newest first with early stopping."""

    def __init__(self, events: list[Event], cap: int):
        super().__init__(cap)
        self._by_key = defaultdict(dict)
        self._by_source = defaultdict(list)
        for i, (source, key, value) in enumerate(events):
            self._by_key[key][i] = (source, value)
            self._by_source[source].append((key, i))
        for key in self._by_key:
            self._refresh(key)

    def _refresh(self, key):
        rows = self._by_key[key]
        if not rows:
            del self._by_key[key], self._answers[key]
            return
        last = None
        winners = []
        seen = set()
        for source, value in reversed(rows.values()):
            if last != value:
                seen.clear()
                last = value
            seen.add(source)
            if len(seen) > len(winners):
                winners.append(value)
                if len(winners) == self.cap:
                    break
        self._answers[key] = winners + [None] * (self.cap - len(winners))

    def revoke(self, source: str) -> int:
        entries = self._by_source.pop(source, ())
        changed = set()
        for key, i in entries:
            del self._by_key[key][i]
            changed.add(key)
        for key in changed:
            self._refresh(key)
        return len(entries)


class SQLite(_Answers):
    """In-memory indexed SQLite with a gaps-and-islands query per changed key."""

    _runs = """
        WITH edges AS (
            SELECT i, src, val, val IS NOT lag(val) OVER (ORDER BY i) AS start
            FROM events WHERE slot = ?
        ), runs AS (
            SELECT src, val, sum(start) OVER (ORDER BY i) AS r FROM edges
        )
        SELECT val, count(DISTINCT src)
        FROM runs GROUP BY r, val ORDER BY r DESC
    """

    def __init__(self, events: list[Event], cap: int):
        super().__init__(cap)
        self._db = sqlite3.connect(":memory:")
        with self._db:
            self._db.execute("CREATE TABLE events(i INTEGER PRIMARY KEY, src TEXT, slot TEXT, val TEXT)")
            self._db.executemany("INSERT INTO events(src,slot,val) VALUES (?,?,?)", events)
            self._db.execute("CREATE INDEX by_src ON events(src,slot)")
            self._db.execute("CREATE INDEX by_slot ON events(slot,i)")
        for (key,) in self._db.execute("SELECT DISTINCT slot FROM events"):
            self._refresh(key)

    def _refresh(self, key):
        winners = []
        for val, size in self._db.execute(self._runs, (key,)):
            winners.extend([val] * (min(self.cap, size) - len(winners)))
            if len(winners) == self.cap:
                break
        if winners:
            self._answers[key] = winners + [None] * (self.cap - len(winners))
        else:
            self._answers.pop(key, None)

    def revoke(self, source: str) -> int:
        with self._db:
            keys = self._db.execute("SELECT DISTINCT slot FROM events WHERE src=?", (source,)).fetchall()
            removed = self._db.execute("DELETE FROM events WHERE src=?", (source,)).rowcount
            for (key,) in keys:
                self._refresh(key)
        return removed

    def close(self):
        self._db.close()


@dataclass(slots=True)
class _Run:
    key: str
    value: str
    support: set[str]
    left: int | None
    right: int | None = None


class RunIndex(_Answers):
    """Linked runs with session incidence sets and per-threshold priority queues.

    On a merge, the larger support set keeps its run ID. Either ID preserves
    order because the runs are adjacent. Heap entries store only IDs. Stale
    entries are pruned during revoke, so lookup has no deferred scan.
    """

    def __init__(self, events: list[Event], cap: int):
        super().__init__(cap)
        self._counts = Counter()
        self._incidence = defaultdict(set)
        self._runs: dict[int, _Run] = {}
        self._queues = {}
        tails = {}
        for i, (source, key, value) in enumerate(events):
            tail = tails.get(key)
            if tail is None or self._runs[tail].value != value:
                if tail is None:
                    self._queues[key] = [[] for _ in range(cap)]
                else:
                    self._runs[tail].right = i
                self._runs[i] = _Run(key, value, set(), tail)
                tails[key] = i
            self._counts[source] += 1
            self._incidence[source].add(tails[key])
            self._runs[tails[key]].support.add(source)
        for i, run in self._runs.items():
            for j in range(min(cap, len(run.support))):
                self._queues[run.key][j].append(-i)
        for key, queues in self._queues.items():
            for queue in queues:
                heapify(queue)
            self._refresh(key)

    def _refresh(self, key):
        row = []
        for threshold, queue in enumerate(self._queues[key], 1):
            while queue:
                run = self._runs.get(-queue[0])
                if run is not None and len(run.support) >= threshold:
                    row.append(run.value)
                    break
                heappop(queue)
            else:
                row.append(None)
        if row[0] is None:
            del self._answers[key], self._queues[key]
        else:
            self._answers[key] = row

    def _unlink(self, i):
        run = self._runs.pop(i)
        if run.left is not None:
            self._runs[run.left].right = run.right
        if run.right is not None:
            self._runs[run.right].left = run.left
        return run

    def _merge(self, a, b):
        if len(self._runs[a].support) < len(self._runs[b].support):
            a, b = b, a
        kept = self._runs[a]
        old = len(kept.support)
        for src in self._unlink(b).support:
            self._incidence[src].remove(b)
            self._incidence[src].add(a)
            kept.support.add(src)
        for j in range(old, min(self.cap, len(kept.support))):
            heappush(self._queues[kept.key][j], -a)

    def revoke(self, source: str) -> int:
        changed, empty = set(), []
        for i in self._incidence.pop(source, ()):
            run = self._runs[i]
            changed.add(run.key)
            run.support.remove(source)
            if not run.support:
                empty.append(i)
        # Remove the source everywhere before combining any newly adjacent
        # nonempty runs. Any chain of empty runs exposes one pair at its end.
        for i in empty:
            run = self._unlink(i)
            left, right = self._runs.get(run.left), self._runs.get(run.right)
            if left and right and left.support and right.support and left.value == right.value:
                self._merge(run.left, run.right)
        for key in changed:
            self._refresh(key)
        return self._counts.pop(source, 0)
