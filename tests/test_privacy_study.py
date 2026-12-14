import csv
import shutil

import pytest

from privacy_study.corpus import COLUMNS, DATA, blind_rows, generate, load, merge
from privacy_study.public import DOMAIN, mask
from privacy_study.run import RESULTS, binary, summarize, verify


def test_study_family_split_and_unique_dialogues():
    cases = generate()
    assert cases == list(load(DATA/'scenarios.jsonl'))
    assert len(cases) == len({tuple(r['turns']) for r in cases}) == 1250
    assert len({r['family'] for r in cases}) == 50
    assert len({r['turns'][2] for r in cases if r['variant']=='direct'}) == 250
    dev, held = ({r['family'] for r in cases if r['split'] == name} for name in ['dev', 'held'])
    assert len(dev) == 5 and len(held) == 45 and not dev.intersection(held)
    assert all(len(r['turns']) == 3 and all(t.strip() for t in r['turns']) for r in cases)


def test_study_artifacts_and_missing_source(tmp_path):
    verify(RESULTS)
    assert not (tmp_path / 'privacy_sources').exists()
    results = tmp_path / 'results'
    shutil.copytree(RESULTS, results)
    with (results / 'pii.jsonl').open('a', encoding='utf-8') as f:
        f.write('{}\n')
    with pytest.raises(ValueError, match='integrity'):
        verify(results)
    with pytest.raises(ValueError, match='pairs'):
        summarize(results)


def test_binary_f1_all_four_cells_and_offset_checks():
    counts = binary([(True, True)]*2+[(True, False),(False, True),(False, False)])
    assert counts == dict(tp=2, fp=1, fn=1, tn=1, f1=0.666667)
    sample = {'text':'甲的名字是乙。','entities':[{'start':5,'end':6,'text':'乙'}, {'start':0,'end':1,'text':'甲'}]}
    assert mask(sample) == '□的名字是□。'
    sample['entities'][1]['text'] = '丙'
    with pytest.raises(ValueError, match='offsets'):
        mask(sample)
    assert len(DOMAIN) == 49


def save_sheet(path, rows):
    with path.open('w',encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        writer.writerows(rows)


def test_blind_consensus_requires_complete_reviews_and_arbitration(tmp_path):
    rows = blind_rows(generate())
    assert len(rows) == len({r[0] for r in rows}) == 135
    assert all(not row[-1] and not row[-2] for row in rows)
    a,b,j,out = (tmp_path/name for name in ('a.csv','b.csv','judge.csv','out.jsonl'))
    save_sheet(a,rows)
    save_sheet(b,rows)
    with pytest.raises(ValueError, match='Missing'):
        merge(a,b,None,out)
    filled = [[*r[:4],'S1','fixture'] for r in rows]
    save_sheet(a,filled)
    with pytest.raises(ValueError, match='separate'):
        merge(a,a,None,out)
    save_sheet(b,filled[:-1])
    with pytest.raises(ValueError, match='Incomplete'):
        merge(a,b,None,out)
    filled[0][-2] = 'S2'
    save_sheet(b,filled)
    with pytest.raises(ValueError,match='disagreements'):
        merge(a,b,None,out)
    with (tmp_path/'disagreements.csv').open(encoding='utf-8-sig', newline='') as f:
        assert list(csv.reader(f)) == [COLUMNS, rows[0]]
    save_sheet(j, [filled[0]])
    report = merge(a,b,j,out)
    assert report['disagreements'] == 1
    assert sum(r['level']=='S2' for r in load(out)) == 1
    filled[0][1] = 'tampered'
    save_sheet(b,filled)
    with pytest.raises(ValueError, match='changed'):
        merge(a,b,j,out)
