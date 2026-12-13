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


def normalize(text):
    """A deliberately small, shared English suffix normalizer."""
    result = []
    for token in words(text):
        if token in {"s", "ve", "d", "re", "m", "ll", "t"}:
            continue
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "is", "us")):
            token = token[:-1]
        if len(token) > 5 and token.endswith("ing"):
            token = token[:-3]
        elif len(token) > 4 and token.endswith("ed"):
            token = token[:-2]
        result.append(token)
    return result


def union_mass(postings, odds, retention=1.0):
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
    if retention == 1.0:
        return sum(states.values())
    return sum(mass * (1 - (1-retention)**bits.bit_count()) for bits, mass in states.items())


def rank(scores):
    return sorted(range(len(scores)), key=lambda i: (scores[i], i), reverse=True)


class RecallIndex:
    """Session frequency is computed over user turns only, without annotation fields."""

    def __init__(self, sessions, *, stemming=False, distinct=False):
        self.tokenize = normalize if stemming else words
        self.turns = [[self.tokenize(t) for t in (dict.fromkeys(s) if distinct else s)]
                      for s in sessions]
        self.postings = []
        self.df = Counter()
        for turns in self.turns:
            post = defaultdict(int)
            for i, turn in enumerate(turns):
                for token in turn:
                    post[token] |= 1 << i
            self.postings.append(dict(post))
            self.df.update(post.keys())

    def scores(self, question, mode="union", exponent=1.0, retention=1.0):
        if not 0 < retention <= 1:
            raise ValueError("retention outside (0,1]")
        n = len(self.turns)
        cues = sorted(set(self.tokenize(question)) & self.df.keys())
        # Restrict long questions independently of turn multiplicity.
        cues = sorted(cues, key=lambda t: self.df[t])[:16]
        odds = {t: ((n - self.df[t] + .5) / (self.df[t] + .5)) ** exponent for t in cues}
        if mode not in {"union", "pooled", "sum", "max"}:
            raise ValueError(mode)
        scores = []
        for post in self.postings:
            matches = {t: post[t] for t in cues if t in post}
            if mode == "union":
                score = union_mass(matches, odds, retention)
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


class SessionMemory(RecallIndex):
    """Frozen SIGIR study configuration. Supply one list of user texts per session."""
    def __init__(self, sessions):
        super().__init__(sessions, stemming=True, distinct=True)

    def retrieve(self, question, k=5):
        if k < 0:
            raise ValueError("negative result limit")
        return rank(self.scores(question, retention=.5))[:k]
