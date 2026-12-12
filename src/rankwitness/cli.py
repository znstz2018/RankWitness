"""Command-line interface for local and continuous-integration runs."""

from __future__ import annotations

import argparse
from pathlib import Path

from .analysis import analyze
from .output import export
from .spec import TITLES, Bounds


def parser():
    cli = argparse.ArgumentParser(
        prog="rankwitness", description="Audit pandas leaderboard scripts"
    )
    cmd = cli.add_subparsers(dest="command", required=True).add_parser(
        "analyze",
        help="find and replay ranking counterexamples",
        description="Use only trusted source files. Witness confirmation executes Python locally.",
    )
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--entry", default="evaluate", help="one-argument scorer (default evaluate)")
    cmd.add_argument("--out", type=Path, help="report directory (default out/FILE_STEM)")
    cmd.add_argument("--tasks", type=int, default=3, help="maximum tasks per model, 1..8")
    cmd.add_argument("--min-score", type=int, default=0)
    cmd.add_argument("--max-score", type=int, default=100)
    cmd.add_argument("--failure", type=int, help="timeout sentinel (default NaN)")
    cmd.add_argument("--timeout-ms", type=int, default=5000, help="search budget per property")
    cmd.add_argument(
        "--check", choices=list(TITLES), action="append", help="repeatable, default all"
    )
    cmd.add_argument("--no-prune", action="store_true", help="disable abstract proofs")
    cmd.add_argument("--no-minimize", action="store_true", help="skip optional score shrinking")
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        bounds = Bounds(
            args.tasks,
            args.min_score,
            args.max_score,
            args.failure,
            args.timeout_ms,
            not args.no_prune,
            not args.no_minimize,
        )
        dest = args.out or Path("out") / args.file.stem
        source = args.file.read_text(encoding="utf-8-sig")
        if args.file.resolve() in {
            (dest / n).resolve()
            for n in ("report.html", "result.json", "cases.csv", "reproduce.py")
        }:
            raise ValueError("source must be outside the generated output files")
        report = analyze(source, bounds, args.entry, args.check)
        export(report, dest)
    except (ValueError, OSError) as err:
        cli.exit(3, f"rankwitness: {err}\n")
    statuses = set()
    for item in report["findings"]:
        statuses.add(item["status"])
        print(
            f"{item['property']:14} {item['status']:12} {item['elapsed_ms']:5} ms  {item['reason']}"
        )
        if w := item["witness"]:
            print(
                " " * 15,
                w["before"]["scores"],
                "->",
                w["after"]["scores"],
                "tasks",
                w["after"]["used"],
            )
    print("Report:", dest / "report.html")
    return 1 if "CONFIRMED" in statuses else 2 if "UNKNOWN" in statuses else 0
