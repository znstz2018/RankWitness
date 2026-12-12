"""Run the demonstrations and store compact evidence, without machine-specific paths."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from rankwitness.analysis import analyze
from rankwitness.output import export
from rankwitness.spec import Bounds

CASES = {
    "mean": Bounds(),
    "complete": Bounds(),
    "threshold": Bounds(),
    "fallback": Bounds(),
    "fastchat": Bounds(low=1, high=10, failure=-1),
    "mteb": Bounds(),
}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, default=Path("out/studies.json"))
    options = cli.parse_args()
    reports = {}
    for name, bounds in CASES.items():
        path = Path(__file__).resolve().parents[1] / "examples" / f"{name}.py"
        source = path.read_text(encoding="utf-8")
        result = analyze(source, bounds)
        findings = {}
        for f in result["findings"]:
            if f["status"] == "UNKNOWN":
                raise ValueError(f["reason"])
            findings[f["property"]] = f["witness"] or f["status"]
        reports[name] = {
            "sha256_lf": hashlib.sha256(source.encode()).hexdigest(),
            "bounds": asdict(bounds),
            "results": findings,
        }
        export(result, Path("out") / name)
        print(name, [k for k, v in findings.items() if isinstance(v, dict)])
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
