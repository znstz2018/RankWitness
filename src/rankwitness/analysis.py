"""Coordinate parsing, bounded search and independent pandas confirmation."""

from __future__ import annotations

import time
from dataclasses import asdict

import pandas as pd
import z3

from .frontend import parse
from .runtime import replay
from .spec import TITLES, Bounds, Finding, Unsupported
from .symbolic import Inconclusive, Search, abstract_proof


def analyze(source: str, bounds: Bounds | None = None, entry="evaluate", checks=None):
    bounds = bounds or Bounds()
    checks = tuple(TITLES) if checks is None else tuple(dict.fromkeys(checks))
    if not checks or set(checks) - TITLES.keys():
        raise ValueError("invalid property selection")
    report = {
        "source": source,
        "entry": entry,
        "bounds": asdict(bounds),
        "steps": [],
        "findings": [],
        "versions": {"pandas": pd.__version__, "z3": z3.get_version_string()},
    }
    try:
        plan = parse(source, entry)
        timeout_plan = (
            parse(source, entry, timeout=True, missing=bounds.failure is None)
            if plan.branches
            else plan
        )
        if plan.branches:
            report["timeout_path"] = {
                "steps": [asdict(s) for s in timeout_plan.steps],
                "line": timeout_plan.line,
                "aggregate": timeout_plan.aggregate,
                "calls": timeout_plan.calls,
                "branches": timeout_plan.branches,
            }
        report.update(
            entry=plan.entry,
            steps=[asdict(s) for s in plan.steps],
            aggregate=plan.aggregate,
            line=plan.line,
            calls=plan.calls,
            branches=plan.branches,
        )
    except (Unsupported, SyntaxError, RecursionError) as err:
        msg = f"L{err.lineno}: {err.msg}" if isinstance(err, SyntaxError) else str(err)
        report["findings"] = [asdict(Finding(p, "UNKNOWN", msg)) for p in checks]
        return report
    for prop in checks:
        start = time.perf_counter()
        proof = abstract_proof(plan, prop, bounds)
        search = Search(plan, bounds, timeout_plan)
        finding = Finding(prop, "NO_WITNESS", proof or "bounded search exhausted")
        if not proof:
            try:
                hit = search.find(prop)
                if hit:
                    case, old, new, predictions = hit
                    witness = replay(
                        source,
                        plan.entry,
                        report["steps"],
                        plan.aggregate,
                        prop,
                        asdict(case),
                        old,
                        new,
                        report.get("timeout_path"),
                    )
                    for phase, (scores, active) in predictions.items():
                        if scores != witness[phase]["scores"] or active != witness[phase]["active"]:
                            raise ValueError(
                                f"{phase} symbolic scores or contributing rows disagree with replay"
                            )
                    finding = Finding(prop, "CONFIRMED", "replayed with pandas", witness=witness)
            except (Inconclusive, z3.Z3Exception) as err:
                finding = Finding(prop, "UNKNOWN", str(err))
            except (
                ValueError,
                AssertionError,
                KeyError,
                TypeError,
                ArithmeticError,
                NameError,
                AttributeError,
            ) as err:
                finding = Finding(prop, "UNKNOWN", "replay mismatch: " + str(err))
        finding.queries = search.queries
        finding.elapsed_ms = round((time.perf_counter() - start) * 1000)
        report["findings"].append(asdict(finding))
    return report
