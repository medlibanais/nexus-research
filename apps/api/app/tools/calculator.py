"""Deterministic arithmetic: agents request calculations instead of doing arithmetic in-model."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import ToolError, ToolPermission, ToolSpec

_BINOPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS: dict[str, Callable[..., float]] = {
    "round": round,
    "abs": abs,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "log": math.log,
}


class CalculationError(ValueError):
    pass


def evaluate(expression: str) -> float:
    if len(expression) > 200:
        raise CalculationError("expression too long")
    try:
        tree = ast.parse(expression.replace("^", "**"), mode="eval")
    except SyntaxError as exc:
        raise CalculationError("invalid expression") from exc

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int | float)
            and not isinstance(node.value, bool)
        ):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = _eval(node.left), _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise CalculationError("exponent too large")
            return _BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](_eval(node.operand))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS
            and not node.keywords
        ):
            return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
        raise CalculationError(f"unsupported expression element: {type(node).__name__}")

    try:
        result = _eval(tree)
    except ZeroDivisionError as exc:
        raise CalculationError("division by zero") from exc
    if not isinstance(result, int | float) or math.isnan(result) or math.isinf(result):
        raise CalculationError("result is not a finite number")
    return float(result)


class CalculatorInput(BaseModel):
    label: str = Field(max_length=120)
    expression: str = Field(max_length=200)


class CalculatorOutput(BaseModel):
    label: str
    expression: str
    value: float


class CalculatorTool:
    spec = ToolSpec(
        name="calculator",
        description="Evaluate an arithmetic expression deterministically (+ - * / ** %, round/abs/min/max/sqrt/log).",
        input_model=CalculatorInput,
        output_model=CalculatorOutput,
        permissions=frozenset({ToolPermission.COMPUTE}),
        timeout_seconds=2.0,
        error_behavior="Raises ToolError for invalid or unsafe expressions; never evaluates names or attributes.",
        resource_limits="200-character expressions, exponents <= 10.",
    )

    async def run(self, args: BaseModel) -> BaseModel:
        assert isinstance(args, CalculatorInput)
        try:
            value = evaluate(args.expression)
        except CalculationError as exc:
            raise ToolError("calculator", str(exc)) from exc
        return CalculatorOutput(label=args.label, expression=args.expression, value=round(value, 6))
