from cognivm.evidence import measure, Selection
from research.data import after_edit, make_query, selected
from research.rank import bm25, pager


def test_wire_and_l2_adapter():
    snapshot = dict(defs=[dict(file="x.go", id="Go", body="func Go() {}")],
                    tests=[dict(file="x_test.go", id="TestGo", body="// 检查\nGo()", calls=["Go"])])
    q, items, text = make_query(snapshot, ["Go"], 1024)
    for method in (bm25, pager):
        choice = method(q, items, text, ["Go"])
        assert choice == Selection(1, 1)
        wire = "".join(text[i] for i in selected(q, choice))
        assert measure(q, choice) == (0, 1, -len(wire.encode()))
        assert after_edit(q, choice, items, ["x.go"]) == Selection(0, 1)
        assert after_edit(q, choice, items, ["x_test.go"]) == Selection(1, 0)
