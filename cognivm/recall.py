"""Count distinct cue subsets with a single utterance as their witness."""
from __future__ import annotations
from collections import Counter, defaultdict
import math
import re

STOP = frozenset("""
a an the is am are was were be being been and or of in for to it this that these those
you me my your i he she they we them our him his her who what where when how which
do does did done have has had there here about with at can could would should will
on by from as if during out so just told tell mentioned remember any
""".split())


def words(text):
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in STOP]


def union_mass(postings, odds):
    """Unnormalized nonempty mass, with positive odds for choosing each cue.

    A state key is the bitset of turns that still contain the chosen subset.
    State mass never includes the empty subset. Empty witness sets are pruned.
    """
    states = {}
    for cue, bitset in postings.items():
        weight = odds[cue]
        new = states.copy()
        if bitset:
            new[bitset] = new.get(bitset, 0) + weight
        for alive, mass in states.items():
            common = alive & bitset
            if common:
                new[common] = new.get(common, 0) + mass * weight
        states = new
    return sum(states.values())


def rank(scores):
    return sorted(range(len(scores)), key=lambda i: (scores[i], i), reverse=True)


class RecallIndex:
    """Session frequency is computed over user turns only, without annotation fields."""

    def __init__(self, sessions):
        self.turns = [[words(t) for t in s] for s in sessions]
        self.postings = []
        self.df = Counter()
        for turns in self.turns:
            post = defaultdict(int)
            for i, turn in enumerate(turns):
                for token in turn:
                    post[token] |= 1 << i
            self.postings.append(dict(post))
            self.df.update(post.keys())

    def scores(self, question, mode="union", exponent=1.0):
        n = len(self.turns)
        cues = sorted(set(words(question)) & self.df.keys())
        # Restrict long questions independently of turn multiplicity.
        cues = sorted(cues, key=lambda t: self.df[t])[:16]
        odds = {t: ((n - self.df[t] + .5) / (self.df[t] + .5)) ** exponent for t in cues}
        if mode not in {"union", "pooled", "sum", "max"}:
            raise ValueError(mode)
        scores = []
        for post in self.postings:
            matches = {t: post[t] for t in cues if t in post}
            if mode == "union":
                score = union_mass(matches, odds)
            elif mode == "pooled":
                score = math.prod(1 + odds[t] for t in matches) - 1
            else:
                gains = {}
                for t, bits in matches.items():
                    while bits:
                        witness = bits & -bits
                        gains[witness] = gains.get(witness, 1) * (1 + odds[t])
                        bits ^= witness
                values = [v - 1 for v in gains.values()]
                score = sum(values) if mode == "sum" else max(values, default=0)
            scores.append(score)
        return scores

    def retrieve(self, question, k=5):
        return rank(self.scores(question))[:k]
