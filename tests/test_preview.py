import pytest

from research.preview import preview


def test_drop_removes_a_file_as_one_unit():
    snapshot = {
        "defs": [{"id": "A", "file": "a.go", "body": "func A() {}"}],
        "tests": [dict(id="Test" + f, file=f + "_test.go", calls=["A"],
                       body="func Test" + f + "() { A() }") for f in ("Y", "Z")],
    }
    info, wire = preview(snapshot, ["A"], 1000, "Y_test.go")
    assert info["worst"] == info["survived"] == 1
    assert info["final_bytes"] == len(wire) < info["packed_bytes"]
    assert b"TestY" not in wire and b"TestZ" in wire
    assert preview(snapshot, ["A"], 0)[1] == b""
    for goals, drop in [([], None), (["A", "A"], None), (["B"], None), (["A"], "a.go")]:
        with pytest.raises(ValueError):
            preview(snapshot, goals, 1000, drop)
