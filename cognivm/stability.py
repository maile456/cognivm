"""Exact sensitivity of a top-k memory set to diminishing returns."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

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


def _baseline(rows, k):
    if k < 1:
        raise ValueError("positive k required")
    high = max((max(h, default=0) for h in rows), default=0)
    # f0(r)=2*(1-2^-r). Common denominator is 2^(high-1) for high>0.
    scores = [sum(((1 << high) - (1 << (high-r))) * v for r, v in h.items()) for h in rows]
    return high, scores


def _caps(rows, high):
    # Maintain successive differences of sum_r mass[r] * min(r, cap).
    values = [0] * len(rows)
    increments = [sum(h.values()) for h in rows]
    for cap in range(1, high+1):
        for i, h in enumerate(rows):
            values[i] += increments[i]
            increments[i] -= h.get(cap, 0)
        yield cap, values


def certify_histograms(rows, k):
    """Every session uses the same nondecreasing concave reward f, f(0)=0, f(1)=1."""
    high, scores = _baseline(rows, k)
    chosen = rank(scores)
    top = set(chosen[:k])
    for cap, values in _caps(rows, high):
        alt = rank(values)[:k]
        if set(alt) != top:
            return Certificate(chosen, False, cap, alt, False)
    return Certificate(chosen, True, None, None, high == 0)


@dataclass(frozen=True)
class Boundary:
    fraction: Fraction
    attained: bool
    cap: int
    inside: int
    outside: int


def switch_boundary(rows, k):
    """Infimum a for which some (1-a)f0+a*g changes top-k membership.

    g ranges over the same normalized concave functions as the certificate.
    None means stable even at a=1. Return a witnessing pair and cap, preferring
    a closed boundary (the tie itself changes membership) when equally close.
    """
    high, scores = _baseline(rows, k)
    ranking = rank(scores)
    inside, outside = ranking[:k], ranking[k:]
    best = None
    for cap, values in _caps(rows, high):
        for i in inside:
            for j in outside:
                if (values[i], i) > (values[j], j):
                    continue
                gap = scores[i] - scores[j]
                reverse = (values[j] - values[i]) << (high - 1)
                a = Fraction(gap, gap + reverse)
                if best is None or a < best.fraction or (
                        a == best.fraction and j > i and not best.attained):
                    best = Boundary(a, j > i, cap, i, j)
    return best


class CertifiedMemory(SessionMemory):
    def distribution(self, question):
        terms = sorted(set(self.tokenize(question)) & self.df.keys())
        cues = sorted(terms, key=lambda t: self.df[t])[:16]
        weights = {t: (2*(len(self.turns)-self.df[t])+1, 2*self.df[t]+1) for t in cues}
        return [histogram(post, weights) for post in self.postings]

    def certify(self, question, k=5):
        return certify_histograms(self.distribution(question), k)
