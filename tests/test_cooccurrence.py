import pytest
from research.cooccurrence import cases, groups, report


def test_joint_goals_without_label_test():
    pytest.importorskip("scipy")
    snapshot = dict(source="example", defs=[dict(id=g, file="p.go", body="func " + g + "() {}")
                                            for g in ("X", "Y")],
                    tests=[dict(id=name, calls=["X", "Y"], file=name + "_test.go", body=name)
                           for name in ("TestX", "TestY")])
    assert groups(snapshot) == [(("X", "Y"), ["TestX", "TestY"])]
    rows = list(cases(snapshot))
    assert len(rows) == 6
    assert [r["results"]["full"]["score"][0] for r in rows] == [2, 2, 2, 0, 0, 0]
    assert "held out" in report(rows)
    with pytest.raises(ValueError, match="missing paired"):
        report(rows[:-1])
