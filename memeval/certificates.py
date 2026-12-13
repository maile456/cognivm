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


def summarize(rows):
    output = {}
    for name in ("LongMemEval", "LoCoMo"):
        subset = [r for r in rows if r["source"] == name]
        output[name] = dict(n=len(subset), stable=sum(r["stable"] for r in subset),
                            empty=sum(r["empty"] for r in subset),
                            stable_hit=sum(r["stable"] and r["success"] for r in subset),
                            disagreements=sum(r["float_change"] for r in subset),
                            informative=sum(r["stable"] and r["positive_k"] for r in subset),
                            informative_hits=sum(r["stable"] and r["positive_k"] and r["success"]
                                                 for r in subset))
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
        masses = [{int(k): v for k, v in row["masses"].get(str(i), {}).items()}
                  for i in range(len(reference))]
        cert = certify_histograms(masses, 5)
        if (row["id"] != qid or row["source"] != source or row["top"] != cert.ranking[:5] or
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
