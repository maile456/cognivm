"""Compile all byte budgets for one immutable candidate set."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

from .evidence import Query, Selection, _advance, _options, indices


@dataclass(frozen=True)
class Curve:
    maximum: int
    thresholds: tuple[int, ...]
    choices: tuple[Selection, ...]

    def at(self, budget: int) -> Selection:
        if type(budget) is not int or not 0 <= budget <= self.maximum:
            raise ValueError("budget outside compiled range")
        return self.choices[bisect_right(self.thresholds, budget) - 1]


def compile_curve(q: Query) -> Curve:
    """Every non-dominated prefix is a possible budget breakpoint.

    For a fixed group loss limit L, the first k cheapest eligible definitions
    cost no more than any feasible k-set with loss <= L. Err on the low side
    when recording its guarantee: if its true loss is smaller, that lower
    loss limit yields an equal or cheaper k-set. Thus the upper envelope
    over all L is exact. At most (m+1)(m+2)/2 score pairs need storing.
    """
    files = defaultdict(list)
    for i, t in enumerate(q.examples):
        if t.calls:
            files[t.file].append(i)
    frontier = {(0, ()): (0, 0)}
    for f in sorted(files):
        options = _options(q, files[f])
        # A no-more-expensive superset in the same file dominates a subset.
        keep = [(m, v) for m, v in options.items()
                if not any(m != n and m & n == m and w[0] <= v[0] for n, w in options.items())]
        nxt = {}
        for (multi, groups), (price, taken) in frontier.items():
            for hits, (extra, tests) in keep:
                if price + extra <= q.budget:
                    state = _advance(multi, groups, hits, False)
                    choice = price + extra, taken | tests
                    if state not in nxt or choice < nxt[state]:
                        nxt[state] = choice
        frontier = nxt

    order = sorted(range(len(q.definitions)), key=q.definitions.__getitem__)
    candidates = {(0, 0): (0, 0, 0)}
    for (multi, groups), (price, tests) in frontier.items():
        by_rank = defaultdict(int)
        for g in groups:
            for k, i in enumerate(sorted(indices(g), key=q.definitions.__getitem__), 1):
                by_rank[k] |= 1 << i
        pool = multi
        for limit in range(len(by_rank) + 1):
            pool |= by_rank.get(limit, 0)
            cost, mask = price, 0
            for i in order:
                if pool & (1 << i):
                    cost += q.definitions[i]
                    if cost > q.budget:
                        break
                    mask |= 1 << i
                    n = mask.bit_count()
                    score = max(0, n - limit), n
                    choice = cost, mask, tests
                    if score not in candidates or choice < candidates[score]:
                        candidates[score] = choice

    kept, cheapest = [], q.budget + 1
    for score in sorted(candidates, reverse=True):
        cost, mask, tests = candidates[score]
        if cost < cheapest:
            kept.append((cost, Selection(mask, tests)))
            cheapest = cost
    thresholds, choices = zip(*reversed(kept))
    return Curve(q.budget, thresholds, choices)
