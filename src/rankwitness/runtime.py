"""Concrete side of RankWitness. Copied into each standalone reproduction script.

Only replay trusted local source files. This is ordinary Python execution, not a sandbox.
"""

from __future__ import annotations

import math
import operator
from functools import lru_cache

import pandas as pd


@lru_cache(maxsize=16)
def compiled(source):
    return compile(source, "<scorer>", "exec", dont_inherit=True)


def original(source, entry, df):
    env = {"df": df.copy()}
    exec(compiled(source), env)
    result = env[entry](df.copy()) if entry else env["scores"]
    if isinstance(result, pd.DataFrame):
        result = result["score"]
    if not isinstance(result, pd.Series) or not result.index.is_unique:
        raise ValueError("expected a Series indexed by model")
    return result


def mask(frame, pred):
    kind, *parts = pred
    if kind == "and":
        return mask(frame, parts[0]) & mask(frame, parts[1])
    if kind == "or":
        return mask(frame, parts[0]) | mask(frame, parts[1])
    if kind == "not":
        return ~mask(frame, parts[0])
    if kind == "isna":
        return frame.score.isna()
    if kind == "notna":
        return frame.score.notna()
    column, op, value = parts
    operator_name = {"Eq": "eq", "NotEq": "ne", "Lt": "lt", "LtE": "le", "Gt": "gt", "GtE": "ge"}[
        op
    ]
    return getattr(operator, operator_name)(frame[column], value)


def snapshot(source, entry, steps, aggregate, rows):
    df = pd.DataFrame(rows).astype({"score": "float64"})
    scores = original(source, entry, df)
    # Preserve original row indices as lineage even if the scorer projects away task.
    view = df.copy()
    trace = []
    for step in steps:
        op, arg = step["op"], step["arg"]
        if op == "project":
            view = view[arg]
        elif op == "filter":
            view = view[mask(view, arg)]
        elif op == "fill":
            view = view.assign(score=view.score.fillna(arg[0]))
        elif op == "unique":
            view = view.drop_duplicates(["model", "task"])
        elif op == "affine":
            view = view.assign(score=view.score * arg[0] + arg[1])
        else:
            raise ValueError("unknown operation " + op)
        trace.append([int(i) for i in view.index])
    rebuilt = getattr(view.groupby("model")["score"], aggregate)()
    pd.testing.assert_series_equal(
        scores.sort_index(),
        rebuilt.sort_index(),
        check_names=False,
        check_dtype=False,
        check_exact=True,
    )
    values = {m: float(scores.get(m, float("nan"))) for m in ("A", "B")}
    if not all(math.isfinite(s) for s in values.values()):
        raise ValueError("one model lacks a finite aggregate")
    selected = view[view.score.notna()].index
    used = {
        m: sorted({int(df.at[i, "task"]) for i in selected if df.at[i, "model"] == m})
        for m in ("A", "B")
    }
    return dict(rows=rows, scores=values, used=used, trace=trace, active=[int(i) for i in selected])


def violated(prop, case, before, after):
    a, b = before["scores"]["A"], before["scores"]["B"]
    c, d = after["scores"]["A"], after["scores"]["B"]
    target = case["index"] // case["tasks"]
    if prop == "failure":
        return (a < b and c > d) if target == 0 else (b < a and d > c)
    if prop == "duplicate":
        return (a < b and c > d) or (a > b and c < d)
    if prop == "monotonicity":
        return c < a if target == 0 else d < b
    if prop == "coverage":
        return after["used"]["A"] != after["used"]["B"]
    if prop == "dominance":
        values = {(r["model"], r["task"]): r["score"] for r in before["rows"]}
        diffs = [values["A", i] - values["B", i] for i in range(1, case["tasks"] + 1)]
        return (min(diffs) > 0 and a < b) or (max(diffs) < 0 and a > b)
    raise ValueError("unknown property " + prop)


def replay(source, entry, steps, aggregate, prop, case, old_rows, new_rows, timeout_path=None):
    before = snapshot(source, entry, steps, aggregate, old_rows)
    if timeout_path and case["change"] == "failure":
        steps, aggregate = timeout_path["steps"], timeout_path["aggregate"]
    after = snapshot(source, entry, steps, aggregate, new_rows)
    if not violated(prop, case, before, after):
        raise ValueError("pandas did not reproduce the predicted violation")
    return {"case": case, "before": before, "after": after}
