"""Exact call-example packing for a frozen snapshot and one test-file edit.

All sizes include the serialized envelope. Domain names can be forgotten
only after every test in that file has been processed. See TRUE_INNOVATION.md.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Example:
    file: str
    size: int
    calls: int  # bit i iff this test calls requested symbol i


@dataclass(frozen=True)
class Query:
    definitions: tuple[int, ...]
    examples: tuple[Example, ...]
    budget: int

    def __post_init__(self):
        if type(self.budget) is not int or self.budget < 0:
            raise ValueError("expected a non-negative byte budget")
        if any(type(x) is not int or x <= 0 for x in self.definitions):
            raise ValueError("definition sizes must be positive integers")
        for t in self.examples:
            if not t.file or type(t.size) is not int or t.size <= 0:
                raise ValueError("invalid test file or size")
            if type(t.calls) is not int or not 0 <= t.calls < 1 << len(self.definitions):
                raise ValueError("unknown definition bit")


@dataclass(frozen=True)
class Selection:
    definitions: int = 0
    examples: int = 0


def indices(mask: int):
    while mask > 0:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def measure(q: Query, selection: Selection) -> tuple[int, int, int]:
    """Independent score, enumerating invalidations. Higher is better."""
    d, t = selection.definitions, selection.examples
    if not 0 <= d < 1 << len(q.definitions) or not 0 <= t < 1 << len(q.examples):
        raise ValueError("invalid selection")
    size = sum(q.definitions[i] for i in indices(d))
    files = defaultdict(int)
    for i in indices(t):
        test = q.examples[i]
        size += test.size
        files[test.file] |= test.calls & d
    if size > q.budget:
        raise ValueError("selection exceeds byte budget")
    def score(skip):
        mask = 0
        for name, hits in files.items():
            if name != skip:
                mask |= hits
        return mask.bit_count()
    nominal = score(None)
    return min((score(f) for f in files), default=nominal), nominal, -size


def _options(q, members):
    """Knapsack within one domain, keyed by union rather than byte count."""
    best = {0: (0, 0)}
    for i in members:
        t = q.examples[i]
        for mask, (cost, chosen) in list(best.items()):
            price = cost + t.size
            if price <= q.budget:
                key = mask | t.calls
                candidate = price, chosen | (1 << i)
                if key not in best or candidate < best[key]:
                    best[key] = candidate
    return best


def _advance(multi, groups, incoming, labels):
    old = multi
    updated = []
    for group in groups:
        old |= group
        multi |= incoming & group
        remaining = group & ~incoming
        if remaining or labels:
            updated.append(remaining)
    new = incoming & ~old
    if new or labels:
        updated.append(new)
    return multi, tuple(updated if labels else sorted(updated))


def pack(q: Query, *, variant: str = "full", stats: dict | None = None) -> Selection:
    """Maximize worst surviving pairs, then nominal pairs, then minimize bytes.

    Variants are for controlled ablations. 'named' retains file positions,
    'enumerate' scores all affordable definition subsets. Both remain exact.
    'nominal' optimizes pre-edit coverage only. 'single' retains just the
    cheapest test option per requested symbol before the robust search.
    """
    if variant not in {"full", "named", "enumerate", "nominal", "single"}:
        raise ValueError("unknown variant")
    members = defaultdict(list)
    if variant == "single":
        cheapest = {}
        for i, t in enumerate(q.examples):
            for j in indices(t.calls):
                cheapest[j] = min(cheapest.get(j, (t.size, i)), (t.size, i))
        allowed = {i for _, i in cheapest.values()}
    for i, t in enumerate(q.examples):
        if t.calls and (variant != "single" or i in allowed):
            members[t.file].append(i)
    frontier = {(0, ()): (0, 0)}
    transitions = 0
    for name in sorted(members):
        options = _options(q, members[name])
        after = {}
        for (multi, groups), (price, chosen) in frontier.items():
            for hits, (extra, tests) in options.items():
                if price + extra > q.budget:
                    continue
                transitions += 1
                key = _advance(multi, groups, hits, variant == "named")
                candidate = price + extra, chosen | tests
                if key not in after or candidate < after[key]:
                    after[key] = candidate
        frontier = after
    if stats is not None:
        stats.update(states=len(frontier), transitions=transitions)

    @lru_cache(None)
    def ordered(mask):
        return sorted(indices(mask), key=q.definitions.__getitem__)

    best = (0, 0, 0)
    answer = Selection()
    for (multi, groups), (price, tests) in frontier.items():
        groups = tuple(g for g in groups if g)
        if variant == "enumerate":
            mask = multi | sum(groups)  # disjoint
            subset = mask
            while subset:
                cost = price + sum(q.definitions[i] for i in indices(subset))
                if cost <= q.budget:
                    n = subset.bit_count()
                    loss = max(((subset & g).bit_count() for g in groups), default=0)
                    key = n - loss, n, -cost
                    if key > best:
                        best, answer = key, Selection(subset, tests)
                subset = (subset - 1) & mask
            continue
        largest = max(map(int.bit_count, groups), default=0)
        pool = multi
        for limit in range(largest + 1):
            if limit:
                for g in groups:
                    if g.bit_count() >= limit:
                        pool |= 1 << ordered(g)[limit - 1]
            if variant == "nominal" and limit < largest:
                continue
            cost, defs = price, 0
            for i in ordered(pool):
                if cost + q.definitions[i] > q.budget:
                    break
                cost += q.definitions[i]
                defs |= 1 << i
            n = defs.bit_count()
            loss = max(((defs & g).bit_count() for g in groups), default=0)
            key = (n if variant == "nominal" else n - loss), n, -cost
            if key > best:
                best, answer = key, Selection(defs, tests)
    return answer
