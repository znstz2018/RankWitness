"""Shared, solver-independent data contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

TITLES = {
    "failure": "失败后反超",
    "dominance": "逐题占优却落败",
    "monotonicity": "单题提分后总分下降",
    "coverage": "有效题集不一致",
    "duplicate": "重复一行改变胜负",
}
MODELS = ("A", "B")
COLUMNS = ("model", "task", "score", "status")
Row = dict[str, Any]


class Unsupported(ValueError):
    """A statement or call is outside the modeled pandas subset."""


@dataclass(frozen=True)
class Bounds:
    tasks: int = 3
    low: int = 0
    high: int = 100
    failure: int | None = None
    timeout_ms: int = 5000
    prune: bool = True
    minimize: bool = True

    def __post_init__(self) -> None:
        if not 1 <= self.tasks <= 8:
            raise ValueError("tasks must be in 1..8")
        if not -10000 <= self.low <= self.high <= 10000:
            raise ValueError("score bounds must satisfy -10000 <= min <= max <= 10000")
        if self.failure is not None and (
            abs(self.failure) > 10000 or self.low <= self.failure <= self.high
        ):
            raise ValueError(
                "failure sentinel must lie outside the score interval and within ±10000"
            )
        if not 1 <= self.timeout_ms <= 600000:
            raise ValueError("timeout must be 1..600000 ms per property")


@dataclass(frozen=True)
class Step:
    line: int
    op: str
    arg: Any = None


@dataclass(frozen=True)
class Plan:
    source: str
    entry: str
    steps: tuple[Step, ...]
    aggregate: str
    line: int
    calls: tuple[tuple[str, int], ...]
    branches: tuple[tuple[int, bool], ...] = ()


@dataclass
class Finding:
    property: str
    status: str
    reason: str
    queries: int = 0
    elapsed_ms: int = 0
    witness: dict | None = None
