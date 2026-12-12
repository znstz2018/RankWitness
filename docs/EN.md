# RankWitness

[Chinese README](../README.md) · [PDF report](RankWitness.pdf) · [Example output](mean.png)

RankWitness finds small counterexamples to ranking properties in Python/pandas scoring code. It takes a trusted scoring function and an input contract. No model weights or real evaluation records are needed.

```bash
python -m pip install -r requirements-lock.txt .
rankwitness analyze examples/fallback.py
python out/fallback/reproduce.py
```

Use Python 3.12. A confirmed finding sets exit code 1. The output directory contains an offline viewer in Chinese, machine-readable JSON, a CSV and a standalone pandas reproduction. Only use trusted code because replay runs the original scorer.

Two models receive one score per task. The checker looks for a strict win after a timeout, a pointwise winner losing overall, a score increase hurting its model, unequal sets of contributing tasks and a strict rank reversal after appending an exact duplicate. The assumptions are higher-is-better integer scores, two finite comparable aggregates in both runs and at most one edit. A witness describes the consequences of a scoring policy. Whether that behavior is intended is a separate question.

The front end follows a [restricted pandas language](language.md). It lowers row operations and missingness branches into paired arithmetic constraints. Means use bounded denominators to stay in linear integer arithmetic. The solver searches by increasing task count. RankWitness then checks the model against the original Python code and a row-level reconstruction. Unsupported scripts, solver timeouts and replay mismatches yield UNKNOWN.

The [independent finite oracle](../experiments/oracle.py) uses Python fractions. Across 16 controlled programs and five properties, both search configurations matched the reference for 38 positive and 42 negative cases. These results cover one or two tasks with scores from 0 to 4. See [data](../experiments/results.csv), [upstream provenance](../examples/SOURCES.md) and the [full report in Chinese](../REPORT.md).
