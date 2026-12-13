from itertools import product
from functools import reduce
import json
import random

import pytest

from cognivm import CogniVM, PreferenceMemory
from cognivm.preferences import leaf, join


def reference(events, key, q):
    seen = set()
    answer = last = None
    for source, k, value in events:
        if k != key:
            continue
        if last != value:
            last = value
            seen.clear()
        seen.add(source)
        if len(seen) >= q:
            answer = value
    return answer


def test_return_creation_and_forgetting():
    vm = CogniVM()
    m = vm.preferences
    for i, value in enumerate("AABB"):
        m.observe(str(i), "formatter", value)
    assert m.read("formatter") == "B"
    assert m.revoke("3") == 1
    assert m.read("formatter") == "A"
    assert m.read("formatter", 1) == "B"
    assert m.forget_key("formatter") == 3
    assert m.read("formatter", 1) is None
    assert m.revoke("0") == 0
    with pytest.raises(ValueError):
        m.observe("3", "new", "C")
    m = PreferenceMemory([("1","k","A"), ("2","k","B"), ("3","k","A")])
    assert m.read("k") is None
    assert m.revoke("2") == 1
    assert m.read("k") == "A"
    assert m.revoke("2") == 0


def test_canonical_join():
    alphabet = [leaf(i, v, 2) for i, v in product("321", "ab")]
    for seq in product(alphabet, repeat=4):
        expected = reduce(join, seq)
        for i in range(len(seq) + 1):
            assert join(reduce(join, seq[:i], None), reduce(join, seq[i:], None)) == expected


def test_incremental_and_compact():
    rng = random.Random(42)
    m = PreferenceMemory(cap=3)
    stream, withdrawn = [], set()
    for i in range(350):
        if i % 7 == 6:
            source = rng.choice(stream)[0]
            assert m.revoke(source) == sum(x[0] == source for x in stream)
            stream = [e for e in stream if e[0] != source]
            withdrawn.add(source)
        else:
            source = str(rng.randrange(1 + i // 2))
            if source in withdrawn:
                source = f"fresh{i}"
            event = source, rng.choice("abc"), rng.choice("用法例")
            stream.append(event)
            m.observe(*event)
        if i % 41 == 0:
            m.compact()
        for q in (1, 2, 3):
            expected = {k: v for k in "abc" if (v := reference(stream, k, q))}
            assert json.loads(m.prefix(["c", "a", "b"], q)) == expected
            assert m.prefix(["b", "a", "c"], q) == PreferenceMemory(stream, 3).prefix(list("abc"), q)


def test_scope_and_checks():
    m = PreferenceMemory([("s","a","private"), ("s","a","private"), ("other","b","other")])
    assert m.read("a") is None
    assert m.prefix(["b"], 1) == b'{"b":"other"}'
    assert m.prefix([], 1) == b"{}"
    with pytest.raises(ValueError):
        m.read("a", 0)
    with pytest.raises(ValueError):
        m.observe("", "key", "value")
    with pytest.raises(TypeError):
        m.prefix("a")
    assert m.forget_key("a") == 2
    assert m.revoke("s") == 0
