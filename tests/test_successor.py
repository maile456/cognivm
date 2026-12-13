from research.successor import audit, direct_edges


def test_different_binding_in_untouched_test():
    row = dict(goals=["Old.Go"], sizes=[3], files=["old.go", "x_test.go", "y_test.go"],
               tests=[["TestX", 1, 1], ["TestY", 1, 1]], budget=5,
               results={"one": dict(d=1, t=1, next=1), "two": dict(d=1, t=3, next=1)})
    successor = dict(defs=[dict(id="Old.Go", file="old.go")],
                     tests=[dict(id="TestX", file="x_test.go", calls=["New.Go"]),
                            dict(id="TestY", file="y_test.go", calls=["Old.Go"])])
    results = audit(row, ["factory.go"], direct_edges(successor))
    assert results["one"] == dict(next=1, resolved=0, lost=[[0, 0]])
    assert results["two"] == dict(next=1, resolved=1, lost=[[0, 0]])
