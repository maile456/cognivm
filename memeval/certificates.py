"""Recompute exact witness distributions on both public benchmarks."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from cognivm.stability import CertifiedMemory, certify_histograms
from . import locomo
from .metrics import load, read
from .protocol import inputs, stream, all_at


def questions(root):
    for record, row in zip(read(root), stream(), strict=True):
        if record["id"] != row["question_id"]:
            raise ValueError("LongMemEval order mismatch")
        q, sessions = inputs(row)
        yield "LongMemEval", record["id"], record, CertifiedMemory(sessions), q
    data = locomo.corpus()
    last = None
    for record in locomo.verify(root / "locomo.jsonl"):
        if record["excluded"]:
            continue
        i, j = record["sample"], record["question"]
        if last != i:
            memory = CertifiedMemory(locomo.project(data[i]["conversation"])[0])
            last = i
        yield "LoCoMo", f"{i}-{j}", record, memory, data[i]["qa"][j]["question"]


def contested(row):
    """A positive sixth candidate and some support above one are necessary for change."""
    return len(row["masses"]) > 5 and any(
        int(r) > 1 for h in row["masses"].values() for r in h)


def summarize(rows):
    output = {}
    for name in ("LongMemEval", "LoCoMo"):
        subset = [r for r in rows if r["source"] == name]
        active = [r for r in subset if contested(r)]
        output[name] = dict(n=len(subset), stable=sum(r["stable"] for r in subset),
                            empty=sum(r["empty"] for r in subset),
                            stable_hit=sum(r["stable"] and r["success"] for r in subset),
                            disagreements=sum(r["float_change"] for r in subset),
                            more_than_k=sum(len(r["masses"]) > 5 for r in subset),
                            active=len(active), active_stable=sum(r["stable"] for r in active),
                            active_stable_hits=sum(r["stable"] and r["success"] for r in active),
                            active_unstable_hits=sum(not r["stable"] and r["success"] for r in active))
    return output


def run(root):
    path = root / "certificates.jsonl"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for name, qid, r, memory, question in questions(root):
            before = perf_counter_ns()
            rows = memory.distribution(question)
            cert = certify_histograms(rows, 5)
            elapsed = perf_counter_ns() - before
            top = cert.ranking[:5]
            result = dict(source=name, id=qid, stable=cert.stable, empty=cert.empty,
                          positive_k=sum(bool(h) for h in rows) >= 5, top=top, ns=elapsed,
                          success=all_at(top, r["gold"], 5), cap=cert.counterexample_cap,
                          float_change=set(top) != set(r["results"]["Witness"]["rank"][:5]),
                          alternative=cert.alternative,
                          masses={i: h for i,h in enumerate(rows) if h})
            print(json.dumps(result, separators=(",", ":")), file=out)


def verify(root):
    rows = load(root / "certificates.jsonl")
    sources = [("LongMemEval", r["id"], r) for r in read(root)]
    sources.extend(("LoCoMo", f"{r['sample']}-{r['question']}", r)
                   for r in locomo.verify(root / "locomo.jsonl") if r["excluded"] is None)
    for row, (source, qid, r) in zip(rows, sources, strict=True):
        reference = r["results"]["Witness"]["rank"]
        if (not set(row["masses"]) <= set(map(str, reference)) or
                any(not h or any(str(int(k)) != k or int(k) < 1 or type(v) is not int or v < 1
                                 for k, v in h.items()) for h in row["masses"].values())):
            raise ValueError(("invalid histogram", qid))
        masses = [{int(k): v for k, v in row["masses"].get(str(i), {}).items()}
                  for i in range(len(reference))]
        cert = certify_histograms(masses, 5)
        if (not contested(row) and not cert.stable or row["ns"] < 0 or
                row["id"] != qid or row["source"] != source or row["top"] != cert.ranking[:5] or
                row["stable"] != cert.stable or row["empty"] != cert.empty or
                row["positive_k"] != (sum(bool(h) for h in masses) >= 5) or
                row["success"] != all_at(cert.ranking, r["gold"], 5) or
                row["float_change"] != (set(row["top"]) != set(reference[:5])) or
                row["cap"] != cert.counterexample_cap or row["alternative"] != cert.alternative):
            raise ValueError(("certificate mismatch", qid))
    return rows


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if "--verify" not in sys.argv:
        run(root)
    print(json.dumps(summarize(verify(root))))
