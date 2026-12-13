"""Dialogue-level sensitivity for LoCoMo ALL@5, Witness minus StemBM25.

The exact two-sided test swaps the methods jointly for every question in
each dialogue. Under the null the paired results must be invariant under
independent swaps of whole dialogues. This allows dependence within a
dialogue. Shared construction across dialogues could violate the assumption.
With just ten dialogues, treat these tests as exploratory. Leave-one-out
ranges describe sensitivity to omitting a dialogue, not confidence intervals.
"""
import argparse
from collections import defaultdict
from fractions import Fraction
from itertools import product
import json
from pathlib import Path

from .locomo import verify
from .protocol import all_at


DEFAULT = Path(__file__).with_name("results") / "locomo.jsonl"


def sign_flip(differences):
    """Enumerate all cluster signs including ties. Use exact comparisons."""
    values = tuple(map(Fraction, differences))
    if not values:
        raise ValueError("no dialogues")
    observed = abs(sum(values))
    extreme = sum(
        abs(sum(s * x for s, x in zip(signs, values))) >= observed
        for signs in product((-1, 1), repeat=len(values))
    )
    total = 2 ** len(values)
    return dict(extreme=extreme, permutations=total, p_two_sided=extreme / total)


def report(rows):
    """Use locomo.verify(path) rows. Rate differences are percentage points."""
    groups = defaultdict(list)
    for row in rows:
        if row["excluded"] is None:
            groups[row["sample"]].append(row)
    if len(groups) < 2:
        raise ValueError("leave-one-out needs two or more dialogues")

    details = []
    for sample, questions in sorted(groups.items()):
        wins = losses = witness = stem = 0
        for row in questions:
            a, b = [all_at(row["results"][m]["rank"], row["gold"], 5)
                    for m in ("Witness", "StemBM25")]
            wins += int(a and not b)
            losses += int(b and not a)
            witness += a
            stem += b
        n = len(questions)
        details.append(dict(sample=sample, n=n, witness=witness, stem=stem,
                            wins=wins, ties=n-wins-losses, losses=losses,
                            delta=wins-losses, delta_pp=100*(wins-losses)/n))

    n = sum(r["n"] for r in details)
    net = [r["delta"] for r in details]
    rates = [Fraction(r["delta"], r["n"]) for r in details]
    for r, rate in zip(details, rates):
        r["loo_macro_pp"] = float(100 * (sum(rates)-rate) / (len(details)-1))
        r["loo_micro_pp"] = 100 * (sum(net)-r["delta"]) / (n-r["n"])
    def limits(field):
        values = [r[field] for r in details]
        return [min(values), max(values)]
    return dict(n=n, dialogues=len(details), by_dialogue=details,
                macro_pp=float(100*sum(rates)/len(rates)), micro_pp=100*sum(net)/n,
                loo_macro_pp=limits("loo_macro_pp"), loo_micro_pp=limits("loo_micro_pp"),
                macro_flip=sign_flip(rates), micro_flip=sign_flip(net))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=DEFAULT)
    print(json.dumps(report(verify(parser.parse_args().path)), sort_keys=True))
