"""Math tool: evaluate an arithmetic expression safely (spec P3-02, item 11).

The expression is parsed by `simpleeval`, never by `eval`: only the operators and functions listed
here exist, and names other than `pi` and `e` are refused. Exponents and inputs are bounded so an
expression cannot make the worker compute for minutes.
"""

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from pydantic import Field
from simpleeval import InvalidExpression, NumberTooHigh, SimpleEval

from enums.tools import ToolErrorCode
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.chat.contracts import ToolOutcome
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

MAX_EXPRESSION_LENGTH = 1_000
MAX_EXPONENT = 4_000
MAX_POWER_BASE = 10**100
MAX_RESULT_BITS = 10_000
"""About 3,000 digits; a larger integer is refused instead of printed."""

FUNCTIONS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "floor": math.floor,
    "ceil": math.ceil,
    "log": math.log,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
}
NAMES = {"pi": math.pi, "e": math.e}


def _power(base: Any, exponent: Any) -> Any:
    if abs(exponent) > MAX_EXPONENT or abs(base) > MAX_POWER_BASE:
        raise NumberTooHigh(f"The power {base} ** {exponent} is too large.")
    return base**exponent


def _numeric(operation: Callable[..., Any]) -> Callable[..., Any]:
    """Only numbers in and bounded numbers out, so text cannot be repeated and integers cannot explode."""

    def apply(*operands: Any) -> Any:
        if any(isinstance(x, bool) or not isinstance(x, int | float) for x in operands):
            raise TypeError("only numbers can be calculated")
        result = operation(*operands)
        if isinstance(result, int) and result.bit_length() > MAX_RESULT_BITS:
            raise NumberTooHigh("The result is too large.")
        return result

    return apply


OPERATORS: dict[type, Callable[..., Any]] = {
    ast.Add: _numeric(operator.add),
    ast.Sub: _numeric(operator.sub),
    ast.Mult: _numeric(operator.mul),
    ast.Div: _numeric(operator.truediv),
    ast.FloorDiv: _numeric(operator.floordiv),
    ast.Mod: _numeric(operator.mod),
    ast.Pow: _numeric(_power),
    ast.USub: _numeric(operator.neg),
    ast.UAdd: _numeric(operator.pos),
}


class CalculateArgs(ToolArguments):
    expression: str = Field(
        min_length=1,
        max_length=MAX_EXPRESSION_LENGTH,
        description="Arithmetic such as (12.5 * 4) / 3 or sqrt(2) ** 2. Operators: + - * / // % **; functions: "
        "sqrt, abs, round, min, max, floor, ceil, log, exp, sin, cos, tan; constants: pi, e.",
    )


MANIFEST = ToolPluginManifest(
    name="math",
    label="Math",
    description="Evaluate arithmetic expressions exactly instead of letting the model guess.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="calculate",
            label="Calculate",
            description="Evaluates an arithmetic expression.",
            model_description="Evaluate an arithmetic expression and return the result. Use it for any calculation "
            "instead of computing in your head.",
            parameters=schema_of(CalculateArgs),
            hints=ToolHints(read_only=True),
        ),
    ),
)


def calculate(expression: str) -> ToolOutcome:
    evaluator = SimpleEval(operators=OPERATORS, functions=FUNCTIONS, names=NAMES)
    try:
        value = evaluator.eval(expression)
    except ZeroDivisionError:
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, "Division by zero.")
    except (InvalidExpression, SyntaxError, TypeError, ValueError, OverflowError, KeyError) as error:
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"Cannot evaluate {expression}: {error}")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, f"{expression} is not a number.")
    return ToolOutcome.ok(f"{expression} = {value}")


class MathToolPlugin(NativeToolPlugin):
    def __init__(self) -> None:
        super().__init__(MANIFEST, {"calculate": self._calculate})

    def _calculate(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(CalculateArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        return calculate(args.expression)
