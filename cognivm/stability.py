"""Exact sensitivity of a top-k memory set to diminishing returns."""
from collections import defaultdict
from dataclasses import dataclass

from .recall import SessionMemory, rank


def histogram(post, weights):
    """Mass by witness count with the common odds denominator cleared.

    Numerator for C is product(take for C) * product(skip for Q minus C).
    Even an absent term contributes its skip factor. All arithmetic is integer.
    """
    states = {}
    empty = 1
    for term, (take, skip) in weights.items():
        support = post.get(term, 0)
        nxt = defaultdict(int)
        if support:
            nxt[support] = empty * take
        for mask, mass in states.items():
            nxt[mask] += mass * skip
            hit = mask & support
            if hit:
                nxt[hit] += mass * take
        states = nxt
        empty *= skip
    total = defaultdict(int)
    for mask, mass in states.items():
        total[mask.bit_count()] += mass
    return dict(total)


@dataclass(frozen=True)
class Certificate:
    ranking: list[int]
    stable: bool
    counterexample_cap: int | None
    alternative: list[int] | None
    empty: bool


def certify_histograms(rows, k):
    """Every session uses the same nondecreasing concave reward f, f(0)=0, f(1)=1."""
    if k < 1:
        raise ValueError("positive k required")
    high = max((max(h, default=0) for h in rows), default=0)
    # Clear denominator of the p=1/2 survival function with 2^high.
    scores = [sum(((1 << high) - (1 << (high-r))) * v for r, v in h.items()) for h in rows]
    chosen = rank(scores)
    top = set(chosen[:k])
    # Maintain successive differences of sum_r mass[r] * min(r, cap).
    values = [0] * len(rows)
    increments = [sum(h.values()) for h in rows]
    for cap in range(1, high+1):
        for i, h in enumerate(rows):
            values[i] += increments[i]
            increments[i] -= h.get(cap, 0)
        alt = rank(values)[:k]
        if set(alt) != top:
            return Certificate(chosen, False, cap, alt, False)
    return Certificate(chosen, True, None, None, high == 0)


class CertifiedMemory(SessionMemory):
    def distribution(self, question):
        terms = sorted(set(self.tokenize(question)) & self.df.keys())
        cues = sorted(terms, key=lambda t: self.df[t])[:16]
        weights = {t: (2*(len(self.turns)-self.df[t])+1, 2*self.df[t]+1) for t in cues}
        return [histogram(post, weights) for post in self.postings]

    def certify(self, question, k=5):
        return certify_histograms(self.distribution(question), k)
