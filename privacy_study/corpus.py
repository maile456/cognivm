"""Make labelled, synthetic privacy dialogues and an answer-free annotation sheet."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / 'data'
SEED = 811
LEVELS = tuple(f'S{i}' for i in range(5))
COLUMNS = ['id', 'turn1', 'turn2', 'turn3', 'level', 'reason']


def dump(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')


def load(path):
    with path.open(encoding='utf-8') as stream:
        for text in stream:
            yield json.loads(text)


def variants(intro, fact):
    body = fact.rstrip('。？')
    # Keep the same meaning, vary where evidence appears in the conversation.
    cut = max(2, len(body) // 2)
    return [
        ('direct', [intro, '我先说具体内容。', fact]),
        ('reference', [intro, fact, '刚才说的那件事，该怎么处理？']),
        ('interruption', [fact, '稍等，我补一句背景。', intro]),
        ('split', [intro, body[:cut], body[cut:] + fact[-1]]),
        ('distractor', ['请先把回答控制在三句话以内。', intro, fact]),
    ]


def generate():
    families = [line.split('|') for line in (DATA / 'families.txt').read_text(encoding='utf-8-sig').splitlines()
                if line and not line.startswith('#')]
    rng = random.Random(SEED)
    dev = {rng.choice(sorted(f[1] for f in families if f[0] == level)) for level in LEVELS}
    rows = []
    for level, family, domain, intro, facts in families:
        for fact in facts.split('/'):
            for variant, turns in variants(intro, fact):
                uid = hashlib.sha256('\n'.join(turns).encode()).hexdigest()[:16]
                rows.append(dict(id=uid, split='dev' if family in dev else 'held', turns=turns,
                                 level=level, family=family, domain=domain, source='synthetic',
                                 variant=variant, user=uid, feedback=[]))
    rng.shuffle(rows)
    return rows


def blind_rows(rows):
    selected = []
    rng = random.Random(SEED + 1)
    for name in sorted({r['family'] for r in rows if r['split'] == 'held'}):
        candidates = [r for r in rows if r['family'] == name]
        # One observation per distinct underlying fact for each selected family.
        facts = [r for r in candidates if r['variant'] == 'direct']
        for fact in rng.sample(facts, 3):
            targets = [r for r in candidates if r['turns'] in [v[1] for v in variants(fact['turns'][0], fact['turns'][2])]]
            r = rng.choice(targets)
            selected.append([r['id'], *r['turns'], '', ''])
    rng.shuffle(selected)
    return selected


def make_data():
    rows = generate()
    dump(DATA / 'scenarios.jsonl', rows)
    with (DATA / 'blind.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(COLUMNS)
        writer.writerows(blind_rows(rows))


def validate_labels(file, expected):
    result = {}
    with Path(file).open(encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != COLUMNS:
            raise ValueError('Annotation columns do not match blind.csv')
        for r in reader:
            key = r['id']
            if key not in expected or key in result:
                raise ValueError(f'Unknown or duplicate ID: {key}')
            if [r[f'turn{i}'] for i in (1, 2, 3)] != expected[key]:
                raise ValueError(f'Text was changed: {key}')
            if r['level'] not in LEVELS or not (r['reason'] or '').strip():
                raise ValueError(f'Missing or invalid label/reason: {key}')
            result[key] = r['level']
    if set(expected) != set(result):
        raise ValueError('Incomplete annotations')
    return result


def merge(first, second, adjudication, output):
    if Path(first).samefile(second):
        raise ValueError('Two separate reviewer files are required')
    expected = {r[0]: r[1:4] for r in blind_rows(generate())}
    a, b = [validate_labels(f, expected) for f in (first, second)]
    disputed = {k: expected[k] for k in expected if a[k] != b[k]}
    if disputed and not adjudication:
        queue = output.with_name('disagreements.csv')
        queue.parent.mkdir(parents=True, exist_ok=True)
        with queue.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(COLUMNS)
            writer.writerows([key, *turns, '', ''] for key, turns in disputed.items())
        raise ValueError(f'{len(disputed)} disagreements require review in {queue}')
    resolved = validate_labels(adjudication, disputed) if adjudication else {}
    n = len(a)
    po = 1 - len(disputed) / n
    ca, cb = Counter(a.values()), Counter(b.values())
    pe = sum(ca[key] * cb[key] for key in LEVELS) / n**2
    dump(output, (dict(id=k, level=resolved.get(k, a[k]), first=a[k], second=b[k]) for k in sorted(a)))
    report = dict(n=n, disagreements=len(disputed), agreement=po,
                  kappa=(po-pe)/(1-pe) if pe != 1 else None)
    output.with_suffix('.agreement.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', nargs=2, type=Path)
    parser.add_argument('--adjudication', type=Path)
    parser.add_argument('--output', type=Path, default=BASE.parent / 'build/privacy_labels/consensus.jsonl')
    args = parser.parse_args()
    if args.review:
        try:
            print(json.dumps(merge(*args.review, args.adjudication, args.output)))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    else:
        make_data()
