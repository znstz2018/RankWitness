"""Finite structural choices. Scores themselves remain symbolic during search."""

from __future__ import annotations

from dataclasses import dataclass

from .spec import MODELS, Bounds, Row


@dataclass(frozen=True)
class Scenario:
    tasks: int
    change: str
    index: int = -1

    @property
    def size(self):
        return 2 * self.tasks

    @property
    def target(self):
        return MODELS[self.index // self.tasks] if self.index >= 0 else None

    def materialize(self, values: list[int], improved: int | None, bounds: Bounds):
        before: list[Row] = [
            dict(model=MODELS[i // self.tasks], task=1 + i % self.tasks, status="ok", score=v)
            for i, v in enumerate(values)
        ]
        after = [row.copy() for row in before]
        if self.change == "failure":
            after[self.index].update(status="timeout", score=bounds.failure)
        elif self.change == "duplicate":
            after.append(after[self.index].copy())
        elif self.change == "improve":
            after[self.index]["score"] = improved
        return before, after


def scenarios(prop, n):
    if prop in ("coverage", "dominance"):
        yield Scenario(n, "none")
    if prop != "dominance":
        kind = {
            "failure": "failure",
            "coverage": "failure",
            "monotonicity": "improve",
            "duplicate": "duplicate",
        }[prop]
        for i in range(2 * n):
            yield Scenario(n, kind, i)
