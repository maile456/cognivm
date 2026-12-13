"""Independent proof checker for the logged ALL@5 ceiling claims.

The inputs are logged mass histograms and rank/label traces. Re-extraction
of the mass histograms from source conversations is a separate validation.
No retrieval code, numerical optimizer or ceiling generator is imported.
"""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def top(scores, k):
    # Stable sorting starts with newer sessions first, so they win equal scores.
    return sorted(reversed(range(len(scores))), key=scores.__getitem__, reverse=True)[:k]


def distributions(cert, size):
    """Integrate tail counts: min(r,c) = sum over j<=c of [r>=j]."""
    hists = [{} for _ in range(size)]
    for key, hist in cert["masses"].items():
        index = int(key)
        require(str(index) == key and 0 <= index < size and hist, "bad session index")
        for label, value in hist.items():
            r = int(label)
            require(str(r) == label and r > 0 and type(value) is int and value > 0,
                    "bad mass or witness count")
            hists[index][r] = value
    highest = max(max(h, default=0) for h in hists)
    caps, base = [], []
    for hist in hists:
        column = []
        for j in range(1, max(1, highest)+1):
            tail = sum(v for r, v in hist.items() if r >= j)
            column.append((column[-1] if column else 0) + tail)
        caps.append(column)
        base.append(sum(v * (1 - Fraction(1, 2**r)) for r, v in hist.items()))
    return caps, base


def validate_certificate(cert, reference, gold, k=5):
    n = len(reference)
    require(sorted(reference) == list(range(n)) and gold and set(gold) <= set(reference)
            and len(gold) == len(set(gold)), "invalid rank or gold")
    caps, base = distributions(cert, n)
    best = top(base, k)
    require(best == cert["top"] and cert["success"] is (set(gold) <= set(best))
            and cert["float_change"] is (set(best) != set(reference[:k]))
            and cert["empty"] is (not any(base))
            and cert["positive_k"] is (sum(x > 0 for x in base) >= k), "baseline mismatch")
    # Check membership at each extreme reward. The logged cap must be the
    # earliest one to change the selected set, even on unsuccessful queries.
    for c, scores in enumerate(zip(*caps), 1):
        other = top(scores, k)
        if set(other) != set(best):
            require(cert["stable"] is False and cert["cap"] == c
                    and cert["alternative"] == other, "unstable ranking mismatch")
            break
    else:
        require(cert["stable"] is True and cert["cap"] is None
                and cert["alternative"] is None, "stable ranking mismatch")
    return caps


def check_failure(proof, caps, gold, k=5):
    """Check the supplied witness directly, without searching for a separator."""
    target = set(gold)
    require(k > 0 and target and len(target) == len(gold)
            and target <= set(range(len(caps))), "bad coverage target")
    spare = k - len(target)
    cause = proof["cause"]
    if spare < 0 or cause == "capacity":
        require(spare < 0 and cause == "capacity", "capacity mismatch")
        return
    if cause == "recoverable":
        c = proof["cap"]
        require(type(c) is int and 1 <= c <= len(caps[0]), "invalid cap")
        selected = top([scores[c-1] for scores in caps], k)
        require(target <= set(selected), "cap fails to recover every gold session")
        return

    def gap(pair):
        j, g = pair
        require(type(j) is int and type(g) is int and 0 <= j < len(caps)
                and j not in target and g in target, "invalid distractor or gold")
        return [x-y for x, y in zip(caps[j], caps[g], strict=True)]

    def forced(pairs):
        ids = set()
        for pair in pairs:
            diff = gap(pair)
            j, g = pair
            require(j not in ids, "duplicate forced session")
            ids.add(j)
            # An older distractor has to beat the gold by at least one
            # integer mass unit for every cap. Newer distractors may tie.
            require(all(d >= int(j < g) for d in diff), "invalid forced comparison")
        return ids

    if cause == "dominated":
        blockers = forced([(j, proof["gold"]) for j in proof["ahead"]])
        require(len(blockers) > spare, "insufficient forced sessions")
        return
    require(cause == "joint", "unproved classification")
    fixed = forced(proof["fixed"])
    if "pairs" not in proof:
        require(len(fixed) > spare and "ratio" not in proof, "incomplete joint proof")
        return
    a, b = proof["pairs"]
    x, y = gap(a), gap(b)
    require(len(fixed) == spare and a != b and a[0] not in fixed and b[0] not in fixed,
            "joint comparisons must be additional")
    p, q = proof["ratio"]
    require(type(p) is int and type(q) is int and 0 < p < q, "invalid mixture ratio")
    # To fit ALL gold items both extra comparisons must favor gold.
    # Each distractor-minus-gold gap must be <= 0, strictly < 0 when
    # the distractor wins ties. Both weights are positive, so even one
    # strict comparison makes the weighted sum strictly negative.
    strict = a[0] > a[1] or b[0] > b[1]
    for u, v in zip(x, y, strict=True):
        numerator = p*u + (q-p)*v
        require(numerator > 0 or (strict and numerator == 0), "invalid joint separation")


def records(path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def queries(root):
    seen = set()
    for row in records(root / "main.jsonl"):
        qid = row["id"]
        split = "dev" if int(sha256(qid.encode()).hexdigest(), 16) % 5 == 0 else "held"
        require(qid not in seen and not qid.endswith("_abs") and split == row["split"]
                and len(row["sizes"]) == len(row["results"]["Witness"]["rank"]), "main alignment")
        seen.add(qid)
        yield "LongMemEval", qid, split, row
    require(len(seen) == 470, "incomplete LongMemEval")
    seen.clear()
    for row in records(root / "locomo.jsonl"):
        if row["excluded"] is not None:
            continue
        qid = f"{row['sample']}-{row['question']}"
        require(qid not in seen and 1 <= row["category"] <= 4 and
                row["sessions"] == len(row["results"]["Witness"]["rank"]), "LoCoMo alignment")
        seen.add(qid)
        yield "LoCoMo", qid, None, row
    require(len(seen) == 1527, "incomplete LoCoMo")


def verify(root):
    root = Path(root)
    proofs = records(root / "ceilings.jsonl")
    totals = {s: Counter() for s in ("LongMemEval", "held", "LoCoMo")}
    for (source, qid, split, row), cert in zip(
            queries(root), records(root / "certificates.jsonl"), strict=True):
        require((cert["source"], cert["id"]) == (source, qid), "misaligned certificate")
        caps = validate_certificate(cert, row["results"]["Witness"]["rank"], row["gold"])
        result = "success"
        if not cert["success"]:
            proof = next(proofs, None)
            require(proof and (proof["source"], proof["id"], proof["split"]) == (source, qid, split),
                    "missing or misaligned proof")
            check_failure(proof, caps, row["gold"])
            result = proof["cause"]
        totals[source][result] += 1
        if split == "held":
            totals["held"][result] += 1
    require(next(proofs, None) is None, "extra proofs")
    return totals


if __name__ == "__main__":
    print(json.dumps(verify(sys.argv[1]), sort_keys=True))
