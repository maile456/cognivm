"""Independent controls for the single-test-file invalidation experiment."""

from fractions import Fraction

from cognivm.evidence import Query, Selection, indices, measure


def highs(q: Query) -> Selection:
    """Solve the robust objective directly, with a separate row per edit.

    Use d_i, t_j for purchases, z_fi for claims that survive edit f, and
    w for the guaranteed number of claims. An unpaired d_i is never useful,
    so disallow it and count sum(d_i) as nominal coverage. No partition
    equivalence or delayed definition selection is used here.
    """
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    m, n = len(q.definitions), len(q.examples)
    if not m or not n or not q.budget:
        return Selection()
    files = sorted({t.file for t in q.examples})
    columns = m + n + m * len(files) + 1
    costs = q.definitions + tuple(t.size for t in q.examples)
    budget = min(sum(costs), q.budget)
    # One nominal pair dominates every feasible cost difference. One
    # guaranteed pair in turn dominates all nominal and cost differences.
    scale = budget + 1
    objective = np.zeros(columns)
    objective[:m + n] = costs
    objective[:m] -= scale
    objective[-1] = -(m + 1) * scale

    rows = np.zeros((1 + m + len(files) * (2 * m + 1), columns))
    upper = np.zeros(len(rows))
    rows[0, :m + n], upper[0] = costs, budget
    callers = [[j for j, t in enumerate(q.examples) if t.calls & (1 << i)]
               for i in range(m)]
    for i, tests in enumerate(callers):
        rows[1 + i, i] = 1
        for j in tests:
            rows[1 + i, m + j] = -1
    r = 1 + m
    for f, file in enumerate(files):
        z = m + n + f * m
        rows[r, -1], rows[r, z:z + m] = 1, -1  # w <= sum z_fi
        r += 1
        for i, tests in enumerate(callers):
            rows[r, z + i], rows[r, i] = 1, -1  # z_fi <= d_i
            rows[r + 1, z + i] = 1
            for j in tests:
                if q.examples[j].file != file:
                    rows[r + 1, m + j] = -1  # z_fi <= sum of surviving callers
            r += 2
    bounds = np.ones(columns)
    bounds[-1] = m
    result = milp(objective, integrality=1, bounds=Bounds(0, bounds),
                  constraints=LinearConstraint(rows, -np.inf, upper),
                  options={"mip_rel_gap": 0.0})
    if not result.success:
        raise RuntimeError(f"HiGHS failed: {result.message}")
    d = sum(1 << i for i in range(m) if result.x[i] > 0.5)
    t = sum(1 << j for j in range(n) if result.x[m + j] > 0.5)
    answer = Selection(d, t)
    worst, nominal, neg_size = measure(q, answer)
    if (worst, nominal) != (round(result.x[-1]), d.bit_count()) or (
        round(-result.fun) != ((m + 1) * worst + nominal) * scale + neg_size
    ):
        raise ArithmeticError("HiGHS result disagrees with direct replay")
    return answer


def greedy(q: Query) -> Selection:
    """Keep the better of absolute-gain and gain-per-byte greedy runs.

    Each move buys one example with any one missing definition it calls,
    or a backup example alone, or a definition for an existing example.
    Tied worst-case losses can require several backups before w increases.
    Total coverage over all edits breaks such plateaus. Keep the best
    prefix under the actual objective, so speculative backups are optional.
    """
    files = sorted({t.file for t in q.examples})
    m = len(q.definitions)

    def value(s):
        by_file = dict.fromkeys(files, 0)
        for j in indices(s.examples):
            t = q.examples[j]
            by_file[t.file] |= t.calls & s.definitions
        covered = redundant = 0
        for mask in by_file.values():
            redundant |= covered & mask
            covered |= mask
        nominal = covered.bit_count()
        losses = [(mask & ~redundant).bit_count() for mask in by_file.values()]
        worst = nominal - max(losses, default=0)
        return (m + 1) * worst + nominal, len(files) * nominal - sum(losses)

    def moves(s, remaining):
        for j, t in enumerate(q.examples):
            price = 0 if s.examples & (1 << j) else t.size
            if price > remaining:
                continue
            tests = s.examples | (1 << j)
            if price and t.calls & s.definitions:
                yield Selection(s.definitions, tests), price
            for i in indices(t.calls & ~s.definitions):
                cost = price + q.definitions[i]
                if cost <= remaining:
                    yield Selection(s.definitions | (1 << i), tests), cost

    best = Selection()
    for density in (False, True):
        s, remaining = Selection(), q.budget
        while True:
            utility, total = value(s)
            winner = None
            for candidate, cost in moves(s, remaining):
                new_utility, new_total = value(candidate)
                if (new_utility, new_total) <= (utility, total):
                    continue
                divisor = cost if density else 1
                key = (Fraction(new_utility - utility, divisor),
                       Fraction(new_total - total, divisor), -cost)
                if winner is None or key > winner[0]:
                    winner = key, candidate, cost
            if winner is None:
                break
            _, s, cost = winner
            remaining -= cost
            if measure(q, s) > measure(q, best):
                best = s
    return best
