"""A self-contained HTML viewer, replay script and tabular/JSON evidence."""

from __future__ import annotations

import csv
import json
from importlib.resources import files
from pathlib import Path

from .spec import COLUMNS, TITLES

REPLAY = """
import json

report=json.loads(REPORT_JSON)
confirmed=0
for finding in report["findings"]:
    w=finding["witness"]
    if not w:
        continue
    prop=finding["property"]
    actual=replay(report["source"],report["entry"],report["steps"],report["aggregate"],
                  prop,w["case"],w["before"]["rows"],w["after"]["rows"],report.get("timeout_path"))
    if actual != w:
        raise RuntimeError("Result changed during replay: "+prop)
    confirmed+=1
    print(prop, "CONFIRMED", actual["before"]["scores"], "->", actual["after"]["scores"],
          "effective tasks", actual["after"]["used"])
print(confirmed,"counterexamples reproduced with pandas",pd.__version__)
"""


def export(report, directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "result.json"
    if dest.exists() or any(
        (directory / name).exists() for name in ("reproduce.py", "report.html", "cases.csv")
    ):
        try:
            if json.loads(dest.read_text(encoding="utf-8")).get("format") != "rankwitness/1":
                raise ValueError("not a RankWitness folder")
        except (OSError, ValueError, AttributeError) as err:
            raise ValueError("output files exist; use a different --out folder") from err
    data = {"format": "rankwitness/1", "titles": TITLES, **report}
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False)
    template = files("rankwitness").joinpath("viewer.html").read_text(encoding="utf-8")
    viewer = template.replace("/*DATA*/", payload.replace("<", r"\u003c"))
    runtime = files("rankwitness").joinpath("runtime.py").read_text(encoding="utf-8")
    script = runtime + "\nREPORT_JSON = " + repr(payload) + "\n" + REPLAY
    dest.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    (directory / "report.html").write_text(viewer, encoding="utf-8")
    (directory / "reproduce.py").write_text(script, encoding="utf-8")
    with (directory / "cases.csv").open("w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["property", "phase", "row", *COLUMNS, "contributes"])
        for finding in report["findings"]:
            if w := finding["witness"]:
                for phase in ("before", "after"):
                    for i, row in enumerate(w[phase]["rows"]):
                        writer.writerow(
                            [
                                finding["property"],
                                phase,
                                i + 1,
                                *[row[k] for k in COLUMNS],
                                i in w[phase]["active"],
                            ]
                        )
