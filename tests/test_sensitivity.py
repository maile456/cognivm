from fractions import Fraction

from memeval.sensitivity import curve, compare


def test_scaled_retention():
    for p in range(101):
        values = curve(p, 7)
        assert all(Fraction(v, values[1]) == sum((1-Fraction(p,100))**i for i in range(r))
                   for r,v in enumerate(values))


def test_grid_can_miss_a_cap_switch():
    # D(x) = 1 - 2*x + 2*x^2 > 0, cap-2 margin = -1.
    masses = {str(i): {"1": 100} for i in range(4)}
    masses.update({"4": {"1": 3, "3": 2}, "5": {"2": 4}})
    cert = dict(top=[3, 2, 1, 0, 4], alternative=[3, 2, 1, 0, 5], stable=False,
                masses=masses, id="example", source="demo", success=True)
    row = {"gold": [4], "results": {"Witness": {"rank": list(range(6))}}}
    result = compare(cert, row)
    assert result["changed"] == []
    assert not result["first_cap_hit"]
