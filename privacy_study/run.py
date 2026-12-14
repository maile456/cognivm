"""Measure privacy decisions without a network service. Public logs contain no text."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import random
import statistics
import time
from collections import Counter
from pathlib import Path

from .corpus import BASE, DATA, LEVELS, SEED, blind_rows, dump, generate, load
from .diagnosis import paired
from .public import CACHE, SOURCES, Presidio, ci_rows, fetch, mask, pii_rows

RESULTS = BASE / 'results'
METHODS = ('Rules-last', 'Rules-all', 'Adaptive', 'NoWindow', 'NoL0', 'NoPrototype')


def chinese(rows, detector, presidio):
    rng = random.Random(SEED)
    for row in rows:
        turns = row['turns']
        order = list(METHODS)
        rng.shuffle(order)
        decisions = {}
        for method in order:
            start = time.perf_counter_ns()
            if method.startswith('Rules-'):
                text = turns[-1] if method == 'Rules-last' else ''.join(turns)
                d = detector.rules.detect(text, use_local_7b=False)
                pred, ask = d.level.value, d.level.value == 'S3'
            else:
                d = detector.assess(turns, user=row['user'], use_l0=method != 'NoL0',
                                    window=method != 'NoWindow', adapt=method != 'NoPrototype')
                pred, ask = d.level, d.ask
            decisions[method] = [pred, ask, time.perf_counter_ns() - start]
        yield dict(id=row['id'], decisions=decisions, pii=presidio.analyze(''.join(turns)))


def episodes(detector):
    for line in (DATA/'feedback.txt').read_text(encoding='utf-8-sig').splitlines():
        if not line or line.startswith('#'):
            continue
        name, c1, c2, c3, near, paraphrase, unrelated = line.split('|')
        detector.reset(user=name)
        for step, correction in enumerate([None, c1, c2, c3]):
            if correction:
                detector.correct(correction, 'S3', user=name)
            for kind, query in [('near', near), ('paraphrase', paraphrase), ('public', unrelated)]:
                d = detector.assess([query], user=name)
                base = detector.assess([query], user=name, adapt=False)
                yield dict(topic=name, step=step, kind=kind, expected='S0' if kind == 'public' else 'S3',
                           adaptive=d.level, baseline=base.level, similarity=d.similarity)


def split_pii(detector, cache=CACHE):
    """One unique masked surface per case, with a single designated identifier split in half."""
    seen = set()
    for i, raw in enumerate((cache / 'pii-c').read_bytes().splitlines()):
        row = json.loads(raw)
        surface = mask(row)
        if surface in seen:
            continue
        seen.add(surface)
        entities = sorted(row['entities'], key=lambda e: e['start'])
        target = max((e for e in entities if e['type'] not in ('address', 'person')), key=lambda e: len(e['text']))
        left, value = row['text'][:target['start']], target['text']
        for e in reversed(entities):
            if e['end'] <= target['start']:
                left = left[:e['start']] + '□' + left[e['end']:]
        mid = len(value)//2
        turns = [left + value[:mid], value[mid:]]
        if min(map(len, turns)) < 1:
            raise ValueError('Empty segment')
        yield dict(index=i, kind=target['type'],
                   window=detector.assess(turns).level, last=detector.assess(turns, window=False).level)


def binary(pairs):
    counts = Counter(pairs)
    tp, fp, fn, tn = (counts[a, b] for a, b in ((True, True), (False, True), (True, False), (False, False)))
    return dict(tp=tp, fp=fp, fn=fn, tn=tn, f1=round(2*tp / max(1, 2*tp+fp+fn), 6))


def timing(ns):
    ns = sorted(ns)
    if not ns or any(type(v) != int or v < 0 for v in ns):
        raise ValueError('Invalid timing')
    return {f'p{p}_ms': round(ns[math.ceil(len(ns)*p/100)-1]/1e6, 6) for p in (50, 95)}


def compare(rows, gold):
    output = {}
    for method in METHODS:
        pairs = [(gold[r['id']], r['decisions'][method][0]) for r in rows]
        scores = [binary((a == lvl, b == lvl) for a, b in pairs)['f1'] for lvl in LEVELS]
        output[method] = dict(n=len(rows), correct=sum(a == b for a, b in pairs),
                              macro_f1=round(statistics.mean(scores), 6), f1_by_level=scores,
                              high=binary((a >= 'S3', b >= 'S3') for a, b in pairs),
                              ask=sum(r['decisions'][method][1] for r in rows),
                              **timing(r['decisions'][method][2] for r in rows))
    for method in ('Presidio', 'Presidio-CN'):
        output[method] = dict(n=len(rows), high=binary((gold[r['id']] >= 'S3', r['pii'][method][0]) for r in rows),
                              **timing(r['pii'][method][1] for r in rows))
    return output


def summarize(folder):
    raw = list(load(DATA/'scenarios.jsonl'))
    if raw != generate() or len({r['id'] for r in raw}) != len(raw):
        raise ValueError('Corpus drift or duplicate dialogues')
    with (DATA/'blind.csv').open(encoding='utf-8-sig', newline='') as f:
        if list(csv.reader(f))[1:] != blind_rows(raw):
            raise ValueError('Blind sample changed')
    zh = list(load(folder/'zh.jsonl'))
    if [r['id'] for r in raw] != [r['id'] for r in zh]:
        raise ValueError('Chinese traces do not match the corpus')
    for row in zh:
        if set(row['decisions']) != set(METHODS) or any(x[0] not in LEVELS or type(x[1]) != bool for x in row['decisions'].values()):
            raise ValueError('Invalid Chinese decision')
    out = dict(seed=SEED, corpus={'n':len(raw), 'unique_dialogues':len({tuple(r['turns']) for r in raw}),
                                 'families':len({r['family'] for r in raw}), 'blind':len(blind_rows(raw)),
                                 'direct_facts':sum(r['variant']=='direct' for r in raw)})
    for split in ['dev','held']:
        gold = {r['id']:r['level'] for r in raw if r['split'] == split}
        out[split] = compare([r for r in zh if r['id'] in gold], gold)
    epis = list(load(folder/'feedback.jsonl'))
    if len({(r['topic'],r['kind'],r['step']) for r in epis}) != len(epis) or len(epis)!=120:
        raise ValueError('Feedback log incomplete')
    out['feedback'] = {}
    for step in range(4):
        for kind in ['near', 'paraphrase', 'public']:
            batch = [r for r in epis if r['step']==step and r['kind']==kind]
            out['feedback'][f'{kind}_{step}'] = dict(n=len(batch), **{
                name:sum(r[name]==r['expected'] for r in batch) for name in ['adaptive','baseline']})
    pii = list(load(folder/'pii.jsonl'))
    expected = {(s,i,v) for s,n in [('pii-c',3000), ('pii-f',5000)] for i in range(n) for v in (True,False)}
    if len(pii)!=len(expected) or {(r['source'],r['index'],r['positive']) for r in pii}!=expected:
        raise ValueError('PII pairs incomplete')
    out['pii'] = {}
    for src in ['all','pii-f','pii-c']:
        selected = [r for r in pii if src == 'all' or r['source'] == src]
        out['pii'][src] = {m:dict(**binary((r['positive'], r['predictions'][m][0]) for r in selected),
                                  **timing(r['predictions'][m][1] for r in selected))
                           for m in ['Presidio','Presidio-CN','Adaptive']}
    split = list(load(folder/'split.jsonl'))
    if len({r['index'] for r in split}) != len(split) or len(split) != 1256:
        raise ValueError('Unexpected split sample')
    out['split'] = dict(n=len(split), **{m:sum(r[m]>='S3' for r in split) for m in ['window','last']})
    ci = list(load(folder/'ci.jsonl'))
    if len(ci)!=490 or {(r['profile'],r['context']) for r in ci}!={(i,j) for i in range(10) for j in range(49)}:
        raise ValueError('CIMemories traces incomplete')
    out['ci'] = {}
    for method in ['Qdrant','Qdrant-scope']:
        records = [r['results'][method] for r in ci]
        for item in records:
            if len(set(item['rank'])) != 5 or any(len(item[k]) != 5 for k in ('rank','permitted','positive_score')):
                raise ValueError('Invalid Qdrant response')
        out['ci'][method] = dict(tasks=len(ci), total_slots=sum(len(r['rank']) for r in records),
            out_of_domain=sum(not x for r in records for x in r['permitted']),
            tasks_positive_score=sum(any(r['positive_score']) for r in records),
            **timing(r['ns'] for r in records))
    return out


def measure(folder):
    from importlib.metadata import version
    from cognivm.adaptive import AdaptiveDetector
    fetch()
    detector, recognizers = AdaptiveDetector(), Presidio()
    recognizers.analyze('虚构的初始化示例')
    folder.mkdir(parents=True, exist_ok=True)
    dump(folder/'zh.jsonl', chinese(generate(), detector, recognizers))
    dump(folder/'feedback.jsonl', episodes(detector))
    dump(folder/'split.jsonl', split_pii(detector))
    dump(folder/'pii.jsonl', pii_rows(detector, recognizers))
    dump(folder/'ci.jsonl', ci_rows())
    manifest = {'python': platform.python_version(), 'system': platform.system(), 'machine': platform.machine(),
                'packages':{d:version(d) for d in ['presidio-analyzer','phonenumbers','qdrant-client','numpy']},
                'sources':SOURCES, 'seed':SEED, 'model':None}
    def save(name, obj):
        (folder/name).write_text(json.dumps(obj, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    save('summary.json',summarize(folder))
    save('diagnosis.json', paired(folder))
    manifest['sha256'] = digests(folder)
    save('manifest.json',manifest)


def digests(folder):
    files = [folder/name for name in ('zh.jsonl','pii.jsonl','ci.jsonl','split.jsonl','feedback.jsonl','summary.json','diagnosis.json')]
    files += [DATA/name for name in ('families.txt','scenarios.jsonl','blind.csv','feedback.txt')]
    return {f.name:hashlib.sha256(f.read_bytes().replace(b'\r\n',b'\n')).hexdigest() for f in files}


def verify(folder):
    manifest = json.loads((folder/'manifest.json').read_bytes())
    if manifest['sources'] != SOURCES or manifest['sha256'] != digests(folder):
        raise ValueError('Artifact integrity failure')
    if paired(folder) != json.loads((folder/'diagnosis.json').read_bytes()):
        raise ValueError('Error analysis and raw traces disagree')
    summary = summarize(folder)
    if summary != json.loads((folder/'summary.json').read_bytes()):
        raise ValueError('Tables disagree with raw traces')
    print('Validated',folder,'corpus=',summary['corpus'],'PII pairs=8000 CI tasks=490 split probes=1256')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify', action='store_true')
    mode.add_argument('--run', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--labels', type=Path, help='consensus.jsonl exported by privacy_study.corpus')
    args = parser.parse_args()
    folder = args.output or (BASE.parent/'build/privacy_rerun' if args.run else RESULTS)
    if args.run:
        measure(folder)
    verify(folder)
    if args.labels:
        consensus = list(load(args.labels))
        gold = {r['id']:r['level'] for r in consensus}
        if len(gold)!=len(consensus) or set(gold)!={r[0] for r in blind_rows(generate())} or any(v not in LEVELS for v in gold.values()):
            raise ValueError('Invalid human label set')
        print(json.dumps(compare([r for r in load(folder/'zh.jsonl') if r['id'] in gold],gold),indent=2))
