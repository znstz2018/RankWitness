"""Encode a pair of executions in quantifier-free linear integer arithmetic."""

from __future__ import annotations

import math
import operator
import time
from dataclasses import dataclass

import z3

from .cases import Scenario, scenarios
from .spec import MODELS, Bounds, Plan

COMPARE = {
    "Eq": operator.eq,
    "NotEq": operator.ne,
    "Lt": operator.lt,
    "LtE": operator.le,
    "Gt": operator.gt,
    "GtE": operator.ge,
}


def abstract_proof(plan: Plan, prop: str, bounds: Bounds) -> str | None:
    """Cheap sufficient conditions. Failure to prove anything triggers bounded search."""
    if not bounds.prune or (plan.branches and prop in ("coverage", "failure")):
        return None
    changing = False
    positive = True
    complete = bounds.failure is not None
    for step in plan.steps:
        if step.op == "unique" and prop == "duplicate":
            # Appended rows see exactly the same pointwise operations as their originals.
            return "duplicate removed by (model, task) key"
        if step.op == "filter":
            changing = True
        if step.op == "affine":
            positive = positive and step.arg[0] >= 0
        if step.op == "fill":
            complete = True
    if not changing and prop == "coverage" and complete:
        return "same keys and no excluded score"
    if not changing and positive and prop in ("monotonicity", "dominance"):
        return "monotone aggregate over fixed complete inputs"
    return None


@dataclass
class Cell:
    model: str
    task: int
    status: str
    score: z3.ArithRef
    missing: bool
    live: z3.BoolRef

    def test(self, expr):
        op, *args = expr
        if op == "and":
            return z3.And(self.test(args[0]), self.test(args[1]))
        if op == "or":
            return z3.Or(self.test(args[0]), self.test(args[1]))
        if op == "not":
            return z3.Not(self.test(args[0]))
        if op == "isna":
            return self.missing
        if op == "notna":
            return not self.missing
        col, kind, rhs = args
        if col == "score" and self.missing:
            return kind == "NotEq"  # float NaN, not pandas nullable pd.NA
        return COMPARE[kind](getattr(self, col), rhs)

    def apply(self, plan: Plan, duplicate: bool):
        for step in plan.steps:
            if step.op == "filter":
                self.live = z3.And(self.live, self.test(step.arg))
            elif step.op == "fill" and self.missing:
                self.score = z3.IntVal(step.arg[0])
                self.missing = False
            elif step.op == "affine":
                a, b = step.arg
                self.score = self.score * a + b
            elif step.op == "unique" and duplicate:
                self.live = z3.BoolVal(False)
        return self


@dataclass
class GroupScore:
    defined: z3.BoolRef
    value: z3.ArithRef
    used: list


def aggregate(op, cells, scale):
    used = [z3.And(c.live, not c.missing) for c in cells]
    count = z3.Sum([z3.If(u, 1, 0) for u in used])
    total = z3.Sum([z3.If(u, c.score, 0) for u, c in zip(used, cells, strict=True)])
    defined = count > 0
    if op == "mean":
        # Enumerate only the denominator. The numerator stays symbolic.
        value = z3.Sum(
            [z3.If(count == k, total * (scale // k), 0) for k in range(1, len(cells) + 1)]
        )
    elif op in ("sum", "count"):
        defined = z3.Or([c.live for c in cells])
        value = total if op == "sum" else count
    elif op in ("max", "min"):
        value = z3.IntVal(0)
        found = z3.BoolVal(False)
        for u, c in zip(used, cells, strict=True):
            better = c.score > value if op == "max" else c.score < value
            value = z3.If(z3.And(u, z3.Or(z3.Not(found), better)), c.score, value)
            found = z3.Or(found, u)
    else:
        raise AssertionError(op)
    return GroupScore(defined, value, used)


class Encoding:
    def __init__(self, plan: Plan, bounds: Bounds, n: int, timeout_plan: Plan):
        self.n = n
        self.timeout_plan = timeout_plan
        self.plan = plan
        self.bounds = bounds
        self.scores = [z3.Int(f"x{i}") for i in range(2 * n)]
        self.improved = z3.Int("raised")
        self.scale = math.lcm(*range(1, n + 2))
        self.rows = [self.make(i, x) for i, x in enumerate(self.scores)]
        self.base = self.groups(self.rows)
        self.domain = z3.And([z3.And(x >= bounds.low, x <= bounds.high) for x in self.scores])

    def make(self, i, score, failure=False, duplicate=False, plan=None):
        missing = failure and self.bounds.failure is None
        cell = Cell(
            MODELS[i // self.n],
            i % self.n + 1,
            "timeout" if failure else "ok",
            score,
            missing,
            z3.BoolVal(True),
        )
        return cell.apply(plan or self.plan, duplicate)

    def groups(self, rows, plan=None):
        return [
            aggregate((plan or self.plan).aggregate, [r for r in rows if r.model == m], self.scale)
            for m in MODELS
        ]

    def query(self, prop: str, case: Scenario):
        rows = self.rows.copy()
        constraints = [self.domain, *(g.defined for g in self.base)]
        i = case.index
        if case.change == "improve":
            constraints.extend([self.improved > self.scores[i], self.improved <= self.bounds.high])
            rows[i] = self.make(i, self.improved)
        elif case.change == "failure":
            if self.plan is not self.timeout_plan:
                rows = [self.make(j, x, plan=self.timeout_plan) for j, x in enumerate(self.scores)]
            rows[i] = self.make(
                i, z3.IntVal(self.bounds.failure or 0), failure=True, plan=self.timeout_plan
            )
        elif case.change == "duplicate":
            rows.append(self.make(i, self.scores[i], duplicate=True))
        modified = self.timeout_plan if case.change == "failure" else self.plan
        new = self.groups(rows, modified) if case.change != "none" else self.base
        constraints.extend(g.defined for g in new)
        a, b = (g.value for g in self.base)
        c, d = (g.value for g in new)
        if prop == "failure":
            violation = z3.And(a < b, c > d) if case.target == "A" else z3.And(a > b, c < d)
        elif prop == "duplicate":
            violation = z3.Or(z3.And(a < b, c > d), z3.And(a > b, c < d))
        elif prop == "monotonicity":
            violation = c < a if case.target == "A" else d < b
        elif prop == "dominance":
            pairs = list(zip(self.scores[: self.n], self.scores[self.n :], strict=True))
            violation = z3.Or(
                z3.And(z3.And([x > y for x, y in pairs]), a < b),
                z3.And(z3.And([x < y for x, y in pairs]), a > b),
            )
        elif prop == "coverage":
            violation = z3.Or([x != y for x, y in zip(new[0].used, new[1].used, strict=True)])
        else:
            raise ValueError(prop)
        return z3.simplify(z3.And(*constraints, violation)), new, modified

    def predict(self, model, plan, groups, rows):
        """Decode evidence independently of the Python/pandas execution."""
        divisor = self.scale if plan.aggregate == "mean" else 1
        scores = {}
        active = []
        for name, group in zip(MODELS, groups, strict=True):
            scores[name] = model.eval(group.value, model_completion=True).as_long() / divisor
            indices = [i for i, row in enumerate(rows) if row["model"] == name]
            active.extend(
                i
                for i, u in zip(indices, group.used, strict=True)
                if z3.is_true(model.eval(u, model_completion=True))
            )
        return scores, sorted(active)


class Inconclusive(Exception):
    pass


class Search:
    """Iterative deepening minimizes task count; optional optimization shrinks scores."""

    def __init__(self, plan: Plan, bounds: Bounds, timeout_plan: Plan):
        self.plan = plan
        self.timeout_plan = timeout_plan
        self.bounds = bounds
        self.queries = 0

    def remaining(self):
        ms = int((self.deadline - time.monotonic()) * 1000)
        if ms < 1:
            raise Inconclusive("time budget exhausted")
        return ms

    def find(self, prop):
        self.deadline = time.monotonic() + self.bounds.timeout_ms / 1000
        for n in range(1, self.bounds.tasks + 1):
            enc = Encoding(self.plan, self.bounds, n, self.timeout_plan)
            solver = z3.SolverFor("QF_LIA")
            for case in scenarios(prop, n):
                formula, updated, path = enc.query(prop, case)
                self.remaining()
                if z3.is_false(formula):
                    continue
                solver.push()
                solver.add(formula)
                solver.set(timeout=self.remaining())
                self.queries += 1
                result = solver.check()
                if result == z3.unknown:
                    raise Inconclusive(solver.reason_unknown())
                if result == z3.sat:
                    model = solver.model()
                    terms = enc.scores + ([enc.improved] if case.change == "improve" else [])
                    if self.bounds.minimize:
                        model = self.shrink(formula, terms, model)
                    vals = [model.eval(v, model_completion=True).as_long() for v in terms]
                    before, after = case.materialize(vals[: case.size], vals[-1], self.bounds)
                    predictions = {
                        "before": enc.predict(model, self.plan, enc.base, before),
                        "after": enc.predict(model, path, updated, after),
                    }
                    return case, before, after, predictions
                solver.pop()
        return None

    def shrink(self, formula, terms, fallback):
        try:
            opt = z3.Optimize()
            opt.add(formula)
            opt.minimize(z3.Sum([z3.Abs(x) for x in terms]))
            # Optimizing a score is optional once the smallest task count is known.
            opt.set(timeout=min(250, self.remaining()))
            self.queries += 1
            if opt.check() == z3.sat:
                return opt.model()
        except Inconclusive:
            pass
        return fallback
