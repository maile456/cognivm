"""Paired error analysis. Resampling units are scenario families, not rows."""
from __future__ import annotations

import json
import random
from collections import Counter, defaultdict

from .corpus import DATA, LEVELS, SEED, load


def macro_f1(cm):
    return sum(2 * cm[i][i] / max(1, sum(cm[i]) + sum(row[i] for row in cm))
               for i in range(5)) / 5


def paired(folder, resamples=2000):
    cases = {r['id']:r for r in load(DATA/'scenarios.jsonl') if r['split'] == 'held'}
    methods = ('Adaptive', 'Rules-all')
    counts = defaultdict(lambda: {k:[[0]*5 for _ in LEVELS] for k in methods})
    variants = defaultdict(Counter)
    wrong = defaultdict(list)
    for r in load(folder / 'zh.jsonl'):
        if r['id'] not in cases:
            continue
        row = cases[r['id']]
        actual = int(row['level'][1])
        for method in methods:
            pred = int(r['decisions'][method][0][1])
            counts[row['family']][method][actual][pred] += 1
            variants[row['variant']][method] += int(actual == pred)
            if method == 'Adaptive' and actual != pred:
                wrong[f'S{actual}->S{pred}'].append(row['id'])
        variants[row['variant']]['n'] += 1
    families = sorted(counts)
    strata = [[name for name in families if sum(counts[name]['Adaptive'][i])] for i in range(5)]
    if len(families)!=45 or any(len(s)!=9 for s in strata):
        raise ValueError('Expected nine held families per grade')

    def combine(names, method):
        acc = [[0]*5 for _ in LEVELS]
        for name in names:
            for i, r in enumerate(counts[name][method]):
                if sum(r):
                    for j, v in enumerate(r):
                        acc[i][j] += v
        return acc

    rng = random.Random(SEED)
    distribution = []
    for _ in range(resamples):
        sample = [name for stratum in strata for name in rng.choices(stratum, k=len(stratum))]
        x, y = (macro_f1(combine(sample, method)) for method in methods)
        distribution.append(x-y)
    distribution.sort()
    matrices = {m:combine(families, m) for m in methods}
    x,y = (macro_f1(matrices[m]) for m in methods)
    confidence = [round(distribution[round((resamples-1)*q)],6) for q in [.025,.975]]
    return dict(seed=SEED, families=len(families), iterations=resamples, cm=matrices,
                macro_f1_delta=round(x-y,6), percentile95=confidence,
                correct_per_variant=variants, errors=dict(sorted(wrong.items())))


if __name__ == '__main__':
    from .run import RESULTS
    report = paired(RESULTS)
    print(json.dumps({k:v for k,v in report.items() if k!='errors'}, indent=2))
