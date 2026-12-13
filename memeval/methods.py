"""All text retrieval methods receive the same unannotated user utterances."""
from collections import Counter
import math

from cognivm.recall import RecallIndex, SessionMemory, rank, words, normalize


class BM25:
    def __init__(self, docs):
        self.counts = [Counter(doc) for doc in docs]
        self.sizes = [len(d) for d in docs]
        self.av = (sum(self.sizes) / max(len(docs), 1)) or 1
        self.df = Counter(w for counts in self.counts for w in counts)
        self.idf = {w: math.log((len(docs) + 1) / (f + .5)) for w, f in self.df.items()}

    def scores(self, question, tokenize=words):
        tokens = sorted(set(tokenize(question)) & self.df.keys())
        scores = []
        for counts, size in zip(self.counts, self.sizes):
            penalty = 1.5 * (.25 + .75 * size / self.av)
            scores.append(sum(self.idf[t] * (2.5 * f) / (f + penalty)
                              for t in tokens if (f := counts.get(t, 0))))
        return scores


class Lexical:
    def __init__(self, sessions, method):
        self.method = method
        self.tokenize = normalize if method == "StemBM25" else words
        self.offsets = [len(s) for s in sessions]
        docs = []
        for session in sessions:
            turns = [self.tokenize(t) for t in session]
            if method == "TurnBM25":
                docs.extend(turns)
            else:
                if method == "Summary":
                    # Query-blind extractive centroid. Select two utterances.
                    centroid = Counter(w for t in turns for w in t)
                    def centrality(turn):
                        vec = Counter(turn)
                        return sum(centroid[w]*n for w, n in vec.items()) / math.sqrt(
                            max(1, sum(n*n for n in vec.values())))
                    turns = sorted(turns, key=centrality, reverse=True)[:2]
                docs.append([w for t in turns for w in t])
        self.index = BM25(docs)

    def order(self, question):
        scores = self.index.scores(question, self.tokenize)
        if self.method == "TurnBM25":
            result, start = [], 0
            for count in self.offsets:
                result.append(max(scores[start:start+count], default=0))
                start += count
            return rank(result)
        return rank(scores)


LEXICAL = ("BM25", "TurnBM25", "Summary", "StemBM25")
VARIANTS = {"v0": ("union", 1.), "uniform": ("union", 0.),
            "pooled": ("pooled", 1.), "sum": ("sum", 1.), "max": ("max", 1.)}

FINAL = ("Witness", "NoStem", "NoDistinct", "Uniform", "NoRetention",
         "SessionPool", "TurnSum", "TurnMax")


def build(sessions, name):
    if name in LEXICAL:
        return Lexical(sessions, name).order
    if name == "Witness":
        return lambda q, index=SessionMemory(sessions): index.retrieve(q, len(sessions))
    if name in FINAL:
        index = RecallIndex(sessions, stemming=name != "NoStem", distinct=name != "NoDistinct")
        mode = {"SessionPool": "pooled", "TurnMax": "max", "TurnSum": "sum"}.get(name, "union")
        return lambda q: rank(index.scores(q, mode, float(name != "Uniform"),
                                            1.0 if name == "NoRetention" else .5))
    index = RecallIndex(sessions)
    mode, power = VARIANTS[name]
    return lambda question: rank(index.scores(question, mode, power))
