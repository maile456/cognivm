import json

import pytest

from practical import oracle
from practical.oracle import Event, reference


def test_direct_reference_deduplicates_and_recovers_the_next_source():
    history = [Event('A', 'x', False, 0, 0, 0), Event('A', 'x', False, 0, 1, 1),
               Event('A', 'y', False, 0, 2, 2)]
    assert reference(history[:2], 2) is None
    assert reference(history, 2) == ('A', ('x', 'y'), ('0', '2'), 0, 2, 0)
    assert reference(history[1:], 2) == ('A', ('x', 'y'), ('1', '2'), 0, 2, 0)


def test_direct_reference_resolves_overlapping_leases_and_reversal():
    initial = [Event('A', 'x', True, 0, 0, 0), Event('B', 'x', True, 0, 1, 1),
               Event('A', 'x', True, 0, 2, 2)]
    assert reference(initial, 2) == ('A', ('x',), ('0', '2'), 2, 2, 0)
    assert reference(initial[:-1], 2)[0] == 'B'
    leases = [Event('B', 'x', False, 4, 3, 3), Event('A', 'y', True, 1, 4, 4)]
    assert [reference(initial + leases, t)[2] for t in (4, 5, 7)] == [
        ('4',), ('3',), ('0', '2')]


def test_published_exhaustive_check():
    report = oracle.verify(oracle.PUBLISHED)
    sizes = [1, 24, 24**2, 24**3, 8**4]
    assert report['totals']['histories'] == sum(sizes)
    assert report['totals']['variants'] == sum(n * (i + 1) for i, n in enumerate(sizes))
    assert report['totals']['clocks_checked'] > report['totals']['variants']


def test_report_detects_tampering_and_preserves_existing_run(tmp_path, monkeypatch):
    monkeypatch.setattr(oracle, 'check', lambda: {'trace_sha256': 'expected'})
    oracle.replay(tmp_path)
    assert oracle.verify(tmp_path) == {'trace_sha256': 'expected'}
    with pytest.raises(FileExistsError):
        oracle.replay(tmp_path)
    (tmp_path / 'oracle.json').write_text(json.dumps({'trace_sha256': 'modified'}), encoding='utf-8')
    with pytest.raises(ValueError, match='disagrees'):
        oracle.verify(tmp_path)
