import csv
import json
import subprocess
import sys

import pytest

from rankwitness.analysis import analyze
from rankwitness.cli import main
from rankwitness.frontend import parse
from rankwitness.spec import Bounds

BASE = 'scores = df.groupby("model")["score"].mean()'


@pytest.mark.parametrize(
    "source",
    [
        "bad =",
        'scores = df.groupby("model")["score"].median()',
        'scores = df.groupby("model")["score"].mean(numeric_only=True)',
        'df["score"]=0\n' + BASE,
        'df = df.drop_duplicates(["task"])\n' + BASE,
        'scores = df.groupby("other")["score"].sum()',
        "def evaluate(df):\n    return evaluate(df)",
        "import os\n" + BASE,
        'u = df.copy()\ndf = u[df["score"] > 0]\n' + BASE,
        'if df["task"].any():\n    ' + BASE,
        "def evaluate(df):\n    return df.apply(str)",
        'def evaluate(df):\n    return df.groupby("model")["score"].mean()\nraise ValueError',
        'def evaluate(df):\n    return df.assign(score=df["score"] * 1.1)',
        'df = df.dropna(subset=["score"],inplace=True)\n' + BASE,
    ],
)
def test_reject_unsupported(source):
    report = analyze(source)
    assert {f["status"] for f in report["findings"]} == {"UNKNOWN"}


@pytest.mark.parametrize(
    "args", [{"tasks": 0}, {"tasks": 9}, {"failure": 0}, {"high": -1}, {"timeout_ms": 0}]
)
def test_reject_bad_bounds(args):
    with pytest.raises(ValueError):
        Bounds(**args)


def test_alias_helper_and_source_locations():
    plan = parse(
        """def f(row):
    return row.drop_duplicates(["model","task"])

def score_it(df):
    other = f(df)
    return other.groupby("model")["score"].mean()
""",
        "score_it",
    )
    assert plan.steps[0].line == 2 and plan.steps[0].op == "unique"
    assert plan.line == 6
    assert plan.calls == (("score_it", 4), ("f", 1))


def test_cli_self_contained_outputs(tmp_path):
    script = tmp_path / "input.py"
    folder = tmp_path / "report"
    script.write_text("# </script><script>bad</script>\n" + BASE, encoding="utf-8")
    args = ["analyze", str(script), "--out", str(folder), "--check", "failure"]
    assert main(args) == 1
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    assert result["findings"][0]["witness"]["case"]["tasks"] == 2
    html = (folder / "report.html").read_text(encoding="utf-8")
    assert "<script>bad" not in html and "/*DATA*/" not in html
    with (folder / "cases.csv").open(encoding="utf-8") as fp:
        assert len(list(csv.DictReader(fp))) == 8
    script.unlink()
    proc = subprocess.run(
        [sys.executable, "-I", "reproduce.py"],
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "1 counterexamples reproduced" in proc.stdout
    script.write_text(BASE, encoding="utf-8")
    assert main([*args, "--tasks", "1"]) == 0
    assert "replayed with pandas" not in (folder / "result.json").read_text(encoding="utf-8")
    script.write_text("scores = df", encoding="utf-8")
    assert main(args) == 2


def test_existing_files_preserved(tmp_path):
    user_file = tmp_path / "reproduce.py"
    user_file.write_text("do not replace")
    (tmp_path / "source.py").write_text(BASE)
    with pytest.raises(SystemExit) as exc:
        main(["analyze", str(tmp_path / "source.py"), "--out", str(tmp_path), "--tasks", "1"])
    assert exc.value.code == 3 and user_file.read_text() == "do not replace"
