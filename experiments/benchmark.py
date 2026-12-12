"""Reproduce the oracle comparison, baselines and ablation in REPORT.md."""

from __future__ import annotations

import argparse
import csv
import random
import statistics
from pathlib import Path

from oracle import PROPERTIES, enumerate_domain

from rankwitness.analysis import analyze
from rankwitness.spec import Bounds

# Start with mean and mutate the aggregator, score transformation or row selection.
PIPELINES = {
    "drop": 'df.dropna(subset=["score"])',
    "status": 'df[df["status"] == "ok"]',
    "fill0": "df.fillna(0)",
    "fill4": "df.fillna(4)",
    "invert": 'df.assign(score=4 - df["score"])',
    "double": 'df.assign(score=df["score"] * 2)',
    "threshold": 'df[df["score"] >= 2]',
    "cap": 'df[df["score"] <= 3]',
    "unique": 'df.drop_duplicates(["model", "task"])',
    "complete": 'df.drop_duplicates(["model", "task"]).fillna(0)',
}


def programs():
    for op in ("mean", "sum", "count", "min", "max"):
        yield op, f'def evaluate(df):\n    return df.groupby("model")["score"].{op}()\n'
    for name, expr in PIPELINES.items():
        yield (
            name,
            f'def evaluate(df):\n    t = {expr}\n    return t.groupby("model")["score"].mean()\n',
        )
    yield (
        "fallback",
        """def evaluate(df):
    if df["score"].isna().any():
        df = df.dropna(subset=["score"])
    return df.groupby("model")["score"].mean()
""",
    )


def heuristic(source):
    """A transparent lexical baseline. It never evaluates column values."""
    flags = set()
    if ".mean()" in source or ".min()" in source or ".max()" in source:
        if ".fillna(" not in source:
            flags.update(["failure", "coverage"])
    if (".mean()" in source or ".sum()" in source) and ".drop_duplicates(" not in source:
        flags.add("duplicate")
    if any(token in source for token in (" - ", ">=", "<=")):
        flags.update(["monotonicity", "dominance"])
    return flags


def run(seed=2026, trials=100, samples=10):
    rng = random.Random(seed)
    for name, source in programs():
        truth = list(enumerate_domain(name))
        # Each draw checks all supported single edits for one original table.
        draws = [
            set().union(*(hit for _, hit in rng.sample(truth, samples))) for _ in range(trials)
        ]
        results = {}
        for prune in (True, False):
            r = analyze(source, Bounds(tasks=2, high=4, minimize=False, prune=prune))
            results[prune] = {f["property"]: f for f in r["findings"]}
        for prop in PROPERTIES:
            positives = [n for n, found in truth if prop in found]
            row = {
                "program": name,
                "property": prop,
                "tables": len(truth),
                "positive_tables": len(positives),
                "minimum": min(positives, default=0),
                "lexical": int(prop in heuristic(source)),
                "random_hits": sum(prop in d for d in draws),
            }
            for prune, prefix in [(True, "full"), (False, "no_prune")]:
                f = results[prune][prop]
                count = f["witness"]["case"]["tasks"] if f["witness"] else 0
                row.update(
                    {
                        prefix + "_status": f["status"],
                        prefix + "_tasks": count,
                        prefix + "_checks": f["queries"],
                        prefix + "_ms": f["elapsed_ms"],
                    }
                )
                if f["status"] == "UNKNOWN" or count != row["minimum"]:
                    raise AssertionError((row, f["reason"]))
            yield row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("out/benchmark.csv"))
    args = parser.parse_args()
    rows = list(run())
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    pos = [r for r in rows if r["minimum"]]
    print(
        len(rows), "checks,", len(pos), "existential positives,", len(rows) - len(pos), "negatives"
    )
    print(
        "lexical TP/FP",
        sum(r["lexical"] for r in pos),
        sum(r["lexical"] for r in rows if not r["minimum"]),
    )
    print("random mean TP", sum(r["random_hits"] for r in pos) / 100)
    for prefix in ("full", "no_prune"):
        print(
            prefix,
            "solver calls",
            sum(r[prefix + "_checks"] for r in rows),
            "total ms",
            sum(r[prefix + "_ms"] for r in rows),
            "median ms",
            statistics.median(r[prefix + "_ms"] for r in rows),
        )
    for prop in PROPERTIES:
        subset = [r for r in pos if r["property"] == prop]
        print(prop, len(subset), sum(r["random_hits"] for r in subset) / 100)


if __name__ == "__main__":
    main()
