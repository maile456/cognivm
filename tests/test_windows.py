import pytest
from memeval.windows import cover, span_max, MAX_SPAN


def test_no_boundary_losses():
    parts = list(cover(1001, 300))
    assert parts[-1][1] == 1001
    for i in range(1001):
        assert any(a <= i and b >= min(i+MAX_SPAN, 1001) for a, b in parts)
    with pytest.raises(ValueError):
        list(cover(5, 10))


def test_bounded_span():
    assert span_max([10, 2, 0], [0, 1, 2]) == (12, 0, 2)
    assert span_max([10] + [0]*30, [0]*30 + [12]) == (12, 1, 30)
