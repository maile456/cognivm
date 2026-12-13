"""Reconstruct a particular example from saved session positions and masses."""
import argparse
import json

from cognivm.recall import rank
from .artifacts import PUBLISHED, check_manifest
from . import locomo
from .metrics import load, read


def explain(qid, source="LongMemEval", root=PUBLISHED):
    if source == "LongMemEval":
        index = {r["id"]:r for r in read(root)}
    elif source == "LoCoMo":
        index = {f"{r['sample']}-{r['question']}": r for r in locomo.verify(root/"locomo.jsonl")
                 if not r["excluded"]}
    else:
        raise ValueError("unknown source")
    if qid not in index:
        raise ValueError("unknown or excluded query")
    row = index[qid]
    def pick(name):
        return next((r for r in load(root/(name+".jsonl"))
                     if r["id"] == qid and r["source"] == source), None)
    cert = pick("certificates")
    n = len(row["results"]["Witness"]["rank"])
    hist = [{int(r):v for r,v in cert["masses"].get(str(i),{}).items()} for i in range(n)]
    caps = []
    for j in range(1, 1+max(max(h,default=0) for h in hist)):
        scores = [sum(min(j,r)*v for r,v in h.items()) for h in hist]
        order = rank(scores)
        caps.append(dict(cap=j, top=order[:5], positions=[order.index(g)+1 for g in row["gold"]],
                         hit=set(row["gold"])<=set(order[:5])))
    return dict(source=source, id=qid, gold=row["gold"], top=cert["top"],
                stem=row["results"]["StemBM25"]["rank"][:5], stable=cert["stable"],
                switch=pick("boundaries")["boundary"], caps=caps, failure=pick("ceilings"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    parser.add_argument("--source", default="LongMemEval", choices=["LongMemEval", "LoCoMo"])
    args = parser.parse_args()
    check_manifest(PUBLISHED)
    try:
        result = explain(args.id, args.source)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
