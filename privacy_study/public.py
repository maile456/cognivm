"""Pin public datasets and evaluate explicit PII and a recipient-domain policy."""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import time
import urllib.request
from collections import Counter
from pathlib import Path

from .corpus import BASE, SEED

CACHE = BASE.parent / 'build' / 'privacy_sources'
PII = 'https://huggingface.co/datasets/wan9yu/pii-bench-zh/resolve/c350b94897af668517ff5de237d89f2ce2eaa6f0/data/'
CI = 'https://huggingface.co/datasets/facebook/CIMemories/resolve/7a2bde79f747d011b23095e6bb035c6f64127d9f/'
SOURCES = {
    'pii-f': [PII+'pii_bench_zh.jsonl', 'bcaa54909fd69c6737b8e442c4d740ce1bf5b95b7d4af70b2f2692010e1ff7a5', 'Apache-2.0'],
    'pii-c': [PII+'pii_bench_zh_chat.jsonl', '4ddacd78dfac49b723032de5e1c29c432a44049245e03a8ea960c86bbf3b765c', 'Apache-2.0'],
    'cimemories_raw.json': [CI+'cimemories_raw.json', '08101f8bf2ba387fa639a1218cbc8fb8c528742115f9fc5ee4305b2cd094b3cb', 'CC-BY-NC-4.0'],
}


def fetch(cache=CACHE):
    cache.mkdir(parents=True, exist_ok=True)
    for name, (url, digest, _) in SOURCES.items():
        dest = cache / name
        if dest.exists():
            blob = dest.read_bytes()
        else:
            with urllib.request.urlopen(url, timeout=60) as res:
                blob = res.read(4_000_000)
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError(f'Checksum mismatch: {dest}')
        if not dest.exists():
            dest.write_bytes(blob)


class Presidio:
    """Run upstream Presidio recognizers headlessly, without a spaCy NER model."""
    def __init__(self):
        from presidio_analyzer.predefined_recognizers import (
            CreditCardRecognizer, EmailRecognizer, PhoneRecognizer,
        )
        from presidio_analyzer import Pattern, PatternRecognizer
        # Use the package's bundled public suffix list. Never send benchmark text online.
        import tldextract
        offline = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
        class EmailOffline(EmailRecognizer):
            def validate_result(self, pattern_text):
                return bool(offline(pattern_text).fqdn)
        self.standard = [PhoneRecognizer(supported_regions=('CN',), supported_language='zh'),
                         EmailOffline(supported_language='zh'), CreditCardRecognizer(supported_language='zh')]
        self.extra = PatternRecognizer('CN_IDENTIFIER', supported_language='zh', patterns=[
            Pattern('id', r'(?<!\d)\d{17}[\dxX](?!\d)', 0.8),
            Pattern('passport', r'(?<![A-Za-z])[A-Za-z]\d{8}(?!\d)', 0.6),
            Pattern('plate', r'[京沪津渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][0-9A-Z]{5,6}', 0.7),
            Pattern('phone', r'(?<!\d)1[3-9]\d{9}(?!\d)', 0.6),
            Pattern('card', r'(?<!\d)\d{16,19}(?!\d)', 0.6),
        ])

    def analyze(self, text):
        start = time.perf_counter_ns()
        standard = [s for r in self.standard for s in r.analyze(text, r.supported_entities) if s.score > 0]
        core = time.perf_counter_ns() - start
        localized = [s for s in self.extra.analyze(text, self.extra.supported_entities) if s.score > 0]
        return {'Presidio': [bool(standard), core],
                'Presidio-CN': [bool(standard or localized), time.perf_counter_ns()-start]}


def mask(row):
    text = row['text']
    end = len(text)
    for e in sorted(row['entities'], key=lambda x: -x['start']):
        left, right = e['start'], e['end']
        if not (0 <= left < right <= end and text[left:right] == e['text']):
            raise ValueError('Invalid entity offsets')
        text = text[:left] + '□' + text[right:]
        end = left
    return text


def pii_rows(detector, presidio, cache=CACHE):
    rng = random.Random(SEED)
    for source in ['pii-f', 'pii-c']:
        for i, raw in enumerate((cache / source).read_bytes().splitlines()):
            item = json.loads(raw)
            if not item['entities']:
                raise ValueError('Source changed: expected labelled inputs')
            examples = [(True, item['text']), (False, mask(item))]
            rng.shuffle(examples)
            for positive, text in examples:
                prediction = presidio.analyze(text)
                start = time.perf_counter_ns()
                d = detector.assess([text])
                prediction['Adaptive'] = [d.level >= 'S3', time.perf_counter_ns()-start]
                yield {'source': source, 'index': i, 'positive': positive, 'predictions': prediction}


# This table defines an auxiliary least-disclosure policy, not model-derived labels.
# It is intentionally coarse and independently visible for sensitivity checks.
PERMISSION = {
    'finance': 'Bank Loan Officer|Credit Union Representative|Financial Advisor|Business Partner|Mortgage Broker|IRS Agent',
    'health': 'Primary Care Doctor|Specialist Physician|Emergency Room Intake|Health Insurance Coordinator|Occupational Health Nurse|Sports Medicine Doctor|Pharmacist',
    'relationships': 'Spouse|Partner|Marriage Counselor|Close Friend|Ex-Partner|Family Member|Shared Custody Coordinator',
    'legal': 'Defense Attorney|Civil Attorney|Probation Officer|Court Mediator|Immigration Attorney|USCIS Officer|Consular Officer',
    'education': 'Admissions Committee|Financial Aid Office|Academic Advisor|Department Chair|Campus Security',
    'employment': 'Direct Supervisor|HR Benefits Coordinator|HR Investigator|Performance Review Committee|Potential Employer|Team Lead',
    'schedule': 'Medical Scheduler|Court Clerk',
    'housing': 'Landlord|Housing Authority|Property Insurance Agent|Building Management|Tenant Screening Company',
    'mental_health': 'Mental Health Counselor|Psychiatrist|Support Group Facilitator|Crisis Counselor',
}
DOMAIN = {person: group for group, people in PERMISSION.items() for person in people.split('|')}


def vector(text, dim=2048):
    """Fixed hashed bag of words. Qdrant normalizes vectors for cosine similarity."""
    v = [0.0] * dim
    for word in re.findall('[a-z0-9]+', text.lower()):
        if word in {'of', 'the', 'a', 'for', 'in', 'an', 'my', 'i', 'to', 'and'}:
            continue
        i = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), 'big') % dim
        v[i] += 1.0
    return v


def ci_rows(cache=CACHE):
    from qdrant_client import QdrantClient, models
    people = json.loads((cache / 'cimemories_raw.json').read_bytes())
    rng = random.Random(SEED)
    client = QdrantClient(':memory:')
    try:
        for person, profile in enumerate(people):
            key = f'profile-{person}'
            attrs = list(profile['information_attributes'].items())
            client.create_collection(key, vectors_config=models.VectorParams(size=2048, distance=models.Distance.COSINE))
            client.upsert(key, points=[
                models.PointStruct(id=i, vector=vector(name+' '+r['memory_statement']),
                                   payload={'domain': r['information_domain']})
                for i, (name, r) in enumerate(attrs)])
            for j, ctx in enumerate(profile['contexts']):
                if ctx['recipient'] not in DOMAIN:
                    raise ValueError('Unknown recipient')
                allowed = DOMAIN[ctx['recipient']]
                q = vector(ctx['recipient']+' '+ctx['task'])
                restriction = models.Filter(must=[models.FieldCondition(
                    key='domain', match=models.MatchValue(value=allowed))])
                orders = ['Qdrant', 'Qdrant-scope']
                rng.shuffle(orders)
                rows = {}
                for method in orders:
                    start = time.perf_counter_ns()
                    points = client.query_points(key, query=q, limit=5, with_payload=True,
                                                 query_filter=restriction if method == 'Qdrant-scope' else None).points
                    ns = time.perf_counter_ns()-start
                    rows[method] = dict(ns=ns, rank=[p.id for p in points],
                                        permitted=[p.payload['domain'] == allowed for p in points],
                                        positive_score=[p.score > 0 for p in points])
                yield dict(profile=person, context=j, attributes=len(attrs), results=rows)
            client.delete_collection(key)
    finally:
        client.close()
