"""Rank sensitivity to repeating an existing utterance, with labels kept fixed."""
import json
from pathlib import Path
import sys

from cognivm.recall import normalize
from .methods import build
from .metrics import load, read
from .protocol import inputs, stream, all_at

METHODS = ("StemBM25", "DistinctBM25", "NoDistinct", "Witness")
MODES = ("base", "duplicate", "punctuation")


def order(sessions, q, method):
    if method == "DistinctBM25":
        sessions = [list(dict.fromkeys(s)) for s in sessions]
        method = "StemBM25"
    return build(sessions, method)(q)[:5]


def repeat(sessions, i, j, condition):
    if condition == "base":
        return sessions
    turn = sessions[i][j]
    extra = [turn + ("!"*n if condition == "punctuation" else "") for n in range(1, 9)]
    changed = sessions.copy()
    changed[i] = sessions[i] + extra
    return changed


def probe(record, row):
    if record["id"] != row["question_id"]:
        raise ValueError("misaligned question")
    q, sessions = inputs(row)
    # Same target for every method. The reference selector is excluded from the comparison.
    i = next(i for i in record["results"]["TurnBM25"]["rank"][5:] if sessions[i])
    terms = set(normalize(q))
    j = max(range(len(sessions[i])), key=lambda j: len(terms.intersection(normalize(sessions[i][j]))))
    echoed = dict(row, haystack_sessions=[s + [dict(role="assistant", content=q)]
                                           for s in row["haystack_sessions"]])
    if inputs(echoed) != (q, sessions):
        raise ValueError("assistant affected ranking inputs")
    results = {}
    for condition in MODES:
        modified = repeat(sessions, i, j, condition)
        results[condition] = {m: order(modified, q, m) for m in METHODS}
    return dict(id=record["id"], target=i, turn=j, **results)


def verify(root):
    cases = load(root/"stress.jsonl")
    for row, c in zip(read(root), cases, strict=True):
        reference = row["results"]
        if (row["id"] != c["id"] or c["target"] not in reference["TurnBM25"]["rank"][5:]
                or type(c["turn"]) is not int or c["turn"] < 0):
            raise ValueError("misaligned perturbation")
        for cond in MODES:
            if tuple(c[cond]) != METHODS:
                raise ValueError("missing method")
            for m, top in c[cond].items():
                if (len(top) != 5 or len(set(top)) != 5 or not set(top) <= set(range(len(row["sizes"])))
                        or cond == "base" and m in reference and top != reference[m]["rank"][:5]
                        or cond == "duplicate" and m in ("Witness", "DistinctBM25") and top != c["base"][m]):
                    raise ValueError(("perturbation mismatch", c["id"], m))
        c["gold"] = row["gold"]
        c["split"] = row["split"]
    return cases


def summarize(rows):
    report = {}
    for m in METHODS:
        report[m] = {mode: dict(
            all5=sum(all_at(r[mode][m], r["gold"], 5) for r in rows),
            change=sum(set(r["base"][m]) != set(r[mode][m]) for r in rows),
            reorder=sum(r["base"][m] != r[mode][m] for r in rows)) for mode in MODES}
    return report


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if "--verify" not in sys.argv:
        with (root/"stress.jsonl").open("x", encoding="utf-8", newline="\n") as out:
            for record,row in zip(read(root), stream(), strict=True):
                print(json.dumps(probe(record, row), separators=(",", ":")), file=out, flush=True)
    cases = verify(root)
    print(json.dumps(summarize(cases)))
    print(json.dumps(summarize([c for c in cases if c["split"] == "held"])))
