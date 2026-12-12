"""Lower a deliberately small pandas language to ordered row transformations.

Tables are immutable SSA-like values. Column references in a mask or assignment
must resolve to the same table object, so we never guess pandas index alignment.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, replace
from typing import NoReturn

from .spec import COLUMNS, Plan, Step, Unsupported


def reject(node: ast.AST, why: str) -> NoReturn:
    raise Unsupported(f"L{getattr(node, 'lineno', 1)}: {why}")


def literal(node: ast.AST):
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        reject(node, "expected a literal")
    if type(value) is int and abs(value) > 10000:
        reject(node, "integer literal outside ±10000")
    return value


def keywords(call: ast.Call) -> dict:
    result = {}
    for k in call.keywords:
        if not k.arg or k.arg in result:
            reject(call, "dynamic or duplicate keyword")
        result[k.arg] = literal(k.value)
    return result


@dataclass(frozen=True)
class Table:
    columns: tuple = COLUMNS
    steps: tuple[Step, ...] = ()

    def step(self, node, op, arg=None):
        return replace(self, steps=(*self.steps, Step(node.lineno, op, arg)))

    def check(self, node, column):
        if column not in self.columns:
            reject(node, f"unavailable column {column!r}")


@dataclass(frozen=True)
class Group:
    table: Table
    selected: bool = False


def one_int(node):
    value = literal(node)
    if type(value) is not int:
        reject(node, "expected an integer")
    return value


class Frontend:
    def __init__(self, source: str, entry: str, timeout: bool, missing: bool):
        self.source = source
        self.entry = entry
        self.functions = {}
        self.calls = []
        self.active = set()
        self.branches = []
        self.timeout = timeout
        self.missing = missing

    def parse(self) -> Plan:
        tree = ast.parse(self.source)
        compile(tree, "<scorer>", "exec")
        main = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                if len(node.names) != 1 or node.names[0].name != "pandas":
                    reject(node, "only import pandas is supported")
                if node.names[0].asname not in (None, "pd"):
                    reject(node, "pandas must be imported as pd or pandas")
            elif isinstance(node, ast.FunctionDef):
                args = node.args
                if (
                    node.name in self.functions
                    or node.name in ("pd", "pandas", "df", "scores")
                    or node.decorator_list
                    or node.returns
                    or node.type_comment
                    or len(args.args) != 1
                    or args.args[0].annotation
                    or args.defaults
                    or args.posonlyargs
                    or args.kwonlyargs
                    or args.vararg
                    or args.kwarg
                    or getattr(node, "type_params", None)
                ):
                    reject(node, "expected an undecorated one-argument function")
                self.functions[node.name] = node
            elif not self.docstring(node):
                main.append(node)
        if self.entry in self.functions:
            if main:
                reject(main[0], "module-level execution alongside entry function")
            value = self.invoke(self.functions[self.entry], Table())
        else:
            if self.entry != "evaluate" or not main:
                raise Unsupported(f"entry function {self.entry!r} not found")
            self.entry = ""
            value = self.block(main, {"df": Table()}, top=True)
        if not isinstance(value, Plan):
            raise Unsupported("expected a grouped score as the result")
        return replace(value, calls=tuple(self.calls), branches=tuple(self.branches))

    @staticmethod
    def docstring(node):
        return (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )

    def invoke(self, func, arg):
        if func.name in self.active or len(self.calls) >= 64:
            reject(func, "recursive or excessive helper calls")
        self.calls.append((func.name, func.lineno))
        self.active.add(func.name)
        result = self.block(func.body, {func.args.args[0].arg: arg})
        self.active.remove(func.name)
        return result

    def guard(self, test, env):
        """Specialize the two control-flow paths using the known input layout."""
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return not self.guard(test.operand, env)
        if (
            isinstance(test, ast.Call)
            and isinstance(test.func, ast.Attribute)
            and not test.args
            and not test.keywords
        ):
            pred = test.func.value
            for name, table in env.items():
                if not isinstance(table, Table) or table.steps:
                    continue
                if not any(isinstance(x, ast.Name) and x.id == name for x in ast.walk(pred)):
                    continue
                kind = self.predicate(pred, table, env)
                if test.func.attr == "any" and kind == ("isna",):
                    return self.missing
                if test.func.attr == "all" and kind == ("notna",):
                    return not self.missing
                if test.func.attr == "any" and kind == ("test", "status", "Eq", "timeout"):
                    return self.timeout
        reject(test, "unsupported guard; use an input missing-score or timeout check")

    def block(self, body, env, top=False):
        for index, stmt in enumerate(body):
            if self.docstring(stmt):
                continue
            if isinstance(stmt, ast.If):
                decision = self.guard(stmt.test, env)
                self.branches.append((stmt.lineno, decision))
                edge = stmt.body if decision else stmt.orelse
                return self.block(edge + body[index + 1 :], env.copy(), top)
            if isinstance(stmt, ast.Return) and not top and stmt.value:
                return self.expr(stmt.value, env)
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                name = stmt.targets[0].id
                if name in self.functions or name.startswith("__"):
                    reject(stmt, "function shadowing or reserved name")
                env[name] = self.expr(stmt.value, env)
            else:
                reject(stmt, f"unsupported {type(stmt).__name__}; use immutable assignments")
        if top and "scores" in env:
            return env["scores"]
        raise Unsupported("missing return or module-level scores assignment")

    def column(self, node, table, env):
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and env.get(node.value.id) is table
        ):
            key = literal(node.slice)
            table.check(node, key)
            return key
        reject(node, "column must reference the current frame without index realignment")

    def predicate(self, node, table, env):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd | ast.BitOr):
            return (
                "and" if isinstance(node.op, ast.BitAnd) else "or",
                self.predicate(node.left, table, env),
                self.predicate(node.right, table, env),
            )
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return ("not", self.predicate(node.operand, table, env))
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            key = self.column(node.left, table, env)
            value = literal(node.comparators[0])
            op = type(node.ops[0]).__name__
            numeric = key in ("score", "task")
            if op in ("Eq", "NotEq", "Gt", "GtE", "Lt", "LtE") and type(value) is (
                int if numeric else str
            ):
                return ("test", key, op, value)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("notna", "isna")
            and not node.args
            and not node.keywords
            and self.column(node.func.value, table, env) == "score"
        ):
            return (node.func.attr,)
        reject(node, "unsupported row condition")

    def score(self, node, table, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if (
                node.func.attr == "fillna"
                and len(node.args) == 1
                and not node.keywords
                and self.column(node.func.value, table, env) == "score"
            ):
                return ("fill", one_int(node.args[0]))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Sub | ast.Mult):
            if isinstance(node.left, ast.Subscript):
                key = self.column(node.left, table, env)
                scalar = one_int(node.right)
                left = False
            else:
                key = self.column(node.right, table, env)
                scalar = one_int(node.left)
                left = True
            if key == "score":
                if isinstance(node.op, ast.Mult):
                    return ("affine", scalar, 0)
                if isinstance(node.op, ast.Add):
                    return ("affine", 1, scalar)
                return ("affine", -1, scalar) if left else ("affine", 1, -scalar)
        reject(node, "expected a score transformation such as 100 - df['score']")

    def expr(self, node, env):
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        if isinstance(node, ast.Subscript):
            base = self.expr(node.value, env)
            if isinstance(base, Group) and not base.selected and literal(node.slice) == "score":
                base.table.check(node, "score")
                return Group(base.table, True)
            if not isinstance(base, Table):
                reject(node, "only table and group projections are supported")
            if isinstance(node.slice, ast.List):
                keys = literal(node.slice)
                if not all(type(k) is str and k in base.columns for k in keys) or len(keys) != len(
                    set(keys)
                ):
                    reject(node, "unknown or duplicate projected column")
                return replace(base.step(node, "project", keys), columns=tuple(keys))
            return base.step(node, "filter", self.predicate(node.slice, base, env))
        if isinstance(node, ast.Call):
            if (
                isinstance(node.func, ast.Name)
                and node.func.id in self.functions
                and node.func.id not in env
                and len(node.args) == 1
                and not node.keywords
            ):
                return self.invoke(self.functions[node.func.id], self.expr(node.args[0], env))
            if isinstance(node.func, ast.Attribute):
                base = self.expr(node.func.value, env)
                return self.method(node, base, env)
        reject(node, "unsupported expression or external call")

    def method(self, node, base, env):
        op = node.func.attr
        if isinstance(base, Group):
            ok = base.selected or set(base.table.columns) == {"model", "score"}
            if (
                ok
                and op in ("mean", "sum", "min", "max", "count")
                and not node.args
                and not node.keywords
            ):
                return Plan(self.source, self.entry, base.table.steps, op, node.func.end_lineno, ())
            reject(node, "select score before aggregating; expected mean/sum/min/max/count")
        if not isinstance(base, Table):
            reject(node, "expected a DataFrame")
        if (
            op == "assign"
            and not node.args
            and len(node.keywords) == 1
            and node.keywords[0].arg == "score"
        ):
            base.check(node, "score")
            action = self.score(node.keywords[0].value, base, env)
            return base.step(node, action[0], action[1:])
        args, kw = [literal(a) for a in node.args], keywords(node)
        if op == "copy" and not args and not kw:
            return replace(base)
        if op == "groupby" and (len(args) == 1 and not kw or not args and set(kw) == {"by"}):
            if (args[0] if args else kw["by"]) in ("model", ["model"]):
                base.check(node, "model")
                return Group(base)
        if op == "dropna" and not args and kw in ({"subset": ["score"]}, {"subset": "score"}):
            base.check(node, "score")
            return base.step(node, "filter", ("notna",))
        if op == "fillna" and len(args) == 1 and not kw:
            value = args[0]
            if isinstance(value, dict) and set(value) == {"score"}:
                value = value["score"]
            if type(value) is int and abs(value) <= 10000:
                base.check(node, "score")
                return base.step(node, "fill", (value,))
        if op == "drop_duplicates":
            keys = args[0] if len(args) == 1 else kw.get("subset")
            if (
                len(args) <= 1
                and not (args and "subset" in kw)
                and set(kw) <= {"subset", "keep"}
                and kw.get("keep", "first") == "first"
                and keys in (["model", "task"], ["task", "model"])
            ):
                base.check(node, "model")
                base.check(node, "task")
                return base.step(node, "unique")
        reject(node, f"unsupported .{op} arguments or operation")


def parse(source: str, entry: str = "evaluate", *, timeout=False, missing=False) -> Plan:
    plan = Frontend(source, entry, timeout, missing).parse()
    # Integer-valued scores and sums must be exact in float64 during pandas replay.
    magnitude = 10000
    for step in plan.steps:
        if step.op == "affine":
            a, b = step.arg
            magnitude = abs(a) * magnitude + abs(b)
        if magnitude > 10**8:
            raise Unsupported("arithmetic exceeds exact replay envelope")
    return plan
