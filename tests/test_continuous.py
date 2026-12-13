from fractions import Fraction
from math import comb, factorial
from memeval.continuous import bernstein, depth, halves


def test_integer_intervals():
    for c in ([1, -2, 2], [3, -7, 8, 1], [2], [1, -3, 1, 1, -1, 1]):
        n = len(c)-1
        b = bernstein(c)
        for shift, h in enumerate(halves(b)):
            for i in range(11):
                t = Fraction(i, 10)
                x = (shift+t)/2
                y = sum(a*x**j for j,a in enumerate(c))
                z = sum(a*comb(n,j)*t**j*(1-t)**(n-j) for j,a in enumerate(h))
                assert y * factorial(n) * 2**n == z


def test_endpoint_interior_ties_and_unknown():
    assert depth([1, -1, 2], strict=True) == 1
    assert depth([0, 1], strict=True) is None
    assert depth([0, 1], strict=False) == 0
    assert depth([1, -1, 1], strict=True) is None
    assert depth([1, -1, 1], strict=False) == 1
    assert depth([1, -5, 1], strict=False) is None
    assert depth([1, -1, 2], strict=True, limit=0) is None
