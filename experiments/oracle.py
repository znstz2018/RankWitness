"""Independent finite reference. No pandas, AST, Z3 or RankWitness imports.

An input is a tuple of model A scores followed by model B scores. Append-only
duplicates retain the original task key. Every arithmetic mean uses Fraction.
"""

from fractions import Fraction
from itertools import product

PROPERTIES = ("failure", "dominance", "monotonicity", "coverage", "duplicate")


def score(name, rows):
    values = []
    keys = set()
    has_row = False
    for task, value in rows:
        if name in ("unique", "complete") and task in keys:
            continue
        if value is None and name in ("drop", "status", "fallback"):
            continue
        if name == "threshold" and (value is None or value < 2):
            continue
        if name == "cap" and (value is None or value > 3):
            continue
        has_row = True
        if value is None:
            if name in ("fill0", "complete"):
                value = 0
            elif name == "fill4":
                value = 4
            else:
                continue
        if name == "invert":
            value = 4 - value
        if name == "double":
            value = 2 * value
        values.append(value)
        keys.add(task)
    if name == "sum" and has_row:
        return sum(values), keys
    if name == "count" and has_row:
        return len(values), keys
    if not values:
        return None, keys
    if name == "max":
        return max(values), keys
    if name == "min":
        return min(values), keys
    return Fraction(sum(values), len(values)), keys


def violations(name, raw, high):
    found = set()
    half = len(raw) // 2
    tables = [list(enumerate(raw[:half])), list(enumerate(raw[half:]))]
    a, b = [score(name, t) for t in tables]
    if a[0] is None or b[0] is None:
        return found
    if a[1] != b[1]:
        found.add("coverage")
    for who in (0, 1):
        mine, other = tables[who], tables[1 - who]
        (base, _), (rival, keys) = (a, b) if who == 0 else (b, a)
        if base < rival and all(x > y for (_, x), (_, y) in zip(mine, other, strict=True)):
            found.add("dominance")
        for i, (_, v) in enumerate(mine):
            updated = mine.copy()
            updated[i] = (i, None)
            new, new_keys = score(name, updated)
            if new is not None:
                if new_keys != keys:
                    found.add("coverage")
                if base < rival < new:
                    found.add("failure")
            repeated, _ = score(name, [*mine, mine[i]])
            if repeated is not None and (base - rival) * (repeated - rival) < 0:
                found.add("duplicate")
            for higher in range(v + 1, high + 1):
                updated[i] = (i, higher)
                raised, _ = score(name, updated)
                if raised is not None and raised < base:
                    found.add("monotonicity")
    return found


def enumerate_domain(name, high=4, max_tasks=2):
    for n in range(1, max_tasks + 1):
        for raw in product(range(high + 1), repeat=2 * n):
            yield n, violations(name, raw, high)
