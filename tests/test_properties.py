from pathlib import Path

import pytest

from rankwitness.analysis import analyze
from rankwitness.spec import TITLES, Bounds
from rankwitness.symbolic import Search

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def source(name):
    return (EXAMPLES / (name + ".py")).read_text(encoding="utf-8")


def check(script, **kwargs):
    result = analyze(script, Bounds(tasks=2, minimize=False, **kwargs))
    assert all(f["status"] != "UNKNOWN" for f in result["findings"]), result
    return {f["property"]: f["witness"] for f in result["findings"] if f["witness"]}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("complete", set()),
        ("mean", {"failure", "duplicate", "coverage"}),
        ("inverted", set(TITLES)),
        ("threshold", set(TITLES)),
        ("fallback", {"failure", "duplicate", "coverage"}),
        ("filter", {"failure", "duplicate", "coverage"}),
    ],
)
def test_contracts_with_and_without_proofs(name, expected):
    for prune in [True, False]:
        assert set(check(source(name), prune=prune)) == expected


def test_minimal_failure_and_lineage():
    report = analyze(source("mean"), checks=["failure"])
    finding = report["findings"][0]
    w = finding["witness"]
    assert w["case"]["tasks"] == 2
    assert w["before"]["scores"]["A"] < w["before"]["scores"]["B"]
    assert w["after"]["scores"]["A"] > w["after"]["scores"]["B"]
    assert w["after"]["used"]["B"] == [1, 2]
    assert len(w["after"]["used"]["A"]) == 1
    assert sum(r["status"] == "timeout" for r in w["after"]["rows"]) == 1


def test_two_distinct_missing_value_policies():
    assert "failure" not in check(source("mean"), failure=-1)
    assert "failure" in check(source("fastchat"), failure=-1, low=1, high=10)
    assert "failure" not in check(source("fallback"), failure=-1)
    assert "failure" in check(source("filter"), failure=-1)


@pytest.mark.parametrize("aggregate", ["sum", "min", "max", "count", "mean"])
def test_aggregates(aggregate):
    script = f'scores = df.groupby(by="model")["score"].{aggregate}()'
    w = check(script)
    assert "coverage" in w
    assert ("duplicate" in w) == (aggregate in ("sum", "mean"))
    assert ("failure" in w) == (aggregate in ("min", "mean"))


def test_one_task_and_ties():
    r = analyze(source("mean"), Bounds(tasks=1))
    assert all(f["status"] == "NO_WITNESS" for f in r["findings"])
    assert "failure" not in check(source("mean"), low=0, high=1)


def test_wrong_direction_negative_range_and_scalar_left():
    assert "monotonicity" in check(source("inverted"), low=-5, high=-1)
    for expr in ['df["score"] * -1', '-2 * df["score"]', '10 - df["score"]']:
        assert "dominance" in check(source("inverted").replace('100 - df["score"]', expr))


def test_mask_and_projection():
    src = """
def evaluate(df):
    good = df[(df["score"] >= 0) & ~(df["status"] != "ok")]
    return good[["model","score"]].groupby(["model"]).mean()
"""
    w = check(src)
    assert w["failure"]["after"]["trace"] == [[1, 2, 3], [1, 2, 3]]


def test_control_flow_changes_both_groups():
    src = """
def evaluate(df):
    if (df["status"] == "timeout").any():
        t = df.fillna(100)
        return t.groupby("model")["score"].max()
    return df.groupby("model")["score"].min()
"""
    report = analyze(src, Bounds(tasks=1, failure=None), checks=["failure"])
    assert report["branches"] == ((3, False),)
    assert report["timeout_path"]["branches"] == ((3, True),)
    assert report["findings"][0]["status"] == "CONFIRMED"


def test_timeout_is_not_a_proof(monkeypatch):
    def expire(self):
        self.deadline = 0
        return original(self)

    original = Search.remaining
    monkeypatch.setattr(Search, "remaining", expire)
    f = analyze(source("mean"), checks=["failure"])["findings"][0]
    assert f["status"] == "UNKNOWN" and "budget" in f["reason"]


def test_wrong_replay_is_not_promoted(monkeypatch):
    def disagree(*args):
        raise ValueError("injected disagreement")

    monkeypatch.setattr("rankwitness.analysis.replay", disagree)
    f = analyze(source("mean"), checks=["failure"])["findings"][0]
    assert f["status"] == "UNKNOWN" and "disagreement" in f["reason"]
