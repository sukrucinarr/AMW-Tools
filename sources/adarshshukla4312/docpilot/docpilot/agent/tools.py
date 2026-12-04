"""Safe AST Calculator and Search Tools for DocPilot LangGraph Agent.

This module implements a strictly sandboxed arithmetic calculator that evaluates
mathematical expressions using Python's Abstract Syntax Tree (ast) without eval().
It also provides tools for retrieving chunks from the SEC 10-K filing corpus.
"""

from __future__ import annotations

import ast
import logging
import operator
from typing import Any, Callable

logger = logging.getLogger(__name__)

# Allowed AST binary operators mapped to standard operator functions
_ALLOWED_OPERATORS: dict[type[ast.AST], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

# Allowed AST unary operators
_ALLOWED_UNARY_OPERATORS: dict[type[ast.AST], Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

# Maximum allowed power exponent to prevent ReDoS / CPU exhaustion attacks
_MAX_POWER_EXPONENT: float = 100.0


class CalculatorSecurityError(ValueError):
    """Raised when an expression contains disallowed AST nodes, identifiers, or operations."""


def _eval_node(node: ast.AST) -> float | int:
    """Recursively evaluates an AST node containing only safe arithmetic operations.

    Args:
        node: The AST node to evaluate.

    Returns:
        Evaluated numeric result (int or float).

    Raises:
        CalculatorSecurityError: If any identifier, attribute access, function call,
            import, or disallowed operation is encountered.
        ZeroDivisionError: If division by zero is attempted.
        ValueError: On excessive exponentiation.
    """
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)

    # Allow numbers (Python 3.8+ ast.Constant)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise CalculatorSecurityError(f"Disallowed constant type: {type(node.value).__name__}")

    # Allow unary operations: +x, -x
    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _ALLOWED_UNARY_OPERATORS:
            raise CalculatorSecurityError(f"Disallowed unary operator: {op_type.__name__}")
        operand_val = _eval_node(node.operand)
        return _ALLOWED_UNARY_OPERATORS[op_type](operand_val)

    # Allow binary operations: x + y, x - y, x * y, x / y, x ** y
    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _ALLOWED_OPERATORS:
            raise CalculatorSecurityError(f"Disallowed binary operator: {op_type.__name__}")

        left_val = _eval_node(node.left)
        right_val = _eval_node(node.right)

        # Protect against division by zero
        if op_type is ast.Div:
            if right_val == 0:
                raise ZeroDivisionError("Division by zero in calculation.")

        # Protect against ReDoS CPU exhaustion from huge powers e.g. 2**1000000
        if op_type is ast.Pow:
            if right_val > _MAX_POWER_EXPONENT:
                raise ValueError(f"Exponent {right_val} exceeds maximum allowed limit of {_MAX_POWER_EXPONENT}.")

        return _ALLOWED_OPERATORS[op_type](left_val, right_val)

    # Disallow all other node types (Name, Call, Attribute, Import, Lambda, etc.)
    node_name = type(node).__name__
    raise CalculatorSecurityError(
        f"Security rejection: AST node '{node_name}' is not permitted in financial calculations."
    )


def safe_calculate(expression: str) -> str:
    """Evaluates an arithmetic expression safely using AST parsing.

    Supports:
        - Numbers (integers, floats, negative numbers)
        - Basic arithmetic: +, -, *, /
        - Power: ** (capped at exponent <= 100)
        - Parentheses for grouping: ( )

    Never uses eval(). Rejects all identifiers, function calls, imports, and system calls.

    Args:
        expression: Plain mathematical string e.g. "(60922 - 26974) / 26974 * 100".

    Returns:
        Formatted string representing the numeric result or an error message.
    """
    if not expression or not expression.strip():
        return "Error: Empty calculation expression."

    clean_expr = expression.strip()

    try:
        # Parse expression into AST in 'eval' mode (single expression only, no statements)
        tree = ast.parse(clean_expr, mode="eval")
        result = _eval_node(tree)

        # Format integer results cleanly without trailing '.0'
        if isinstance(result, float) and result.is_integer():
            return str(int(result))
        if isinstance(result, float):
            return f"{result:.6g}"
        return str(result)

    except ZeroDivisionError:
        return "Error: Division by zero."
    except CalculatorSecurityError as sec_err:
        logger.warning("Rejected unsafe calculation attempt: '%s': %s", clean_expr, sec_err)
        return f"Security Error: Disallowed operation in expression: {sec_err}"
    except (SyntaxError, ValueError) as err:
        return f"Calculation Error: Invalid expression '{clean_expr}': {err}"
    except Exception as exc:
        return f"Calculation Error: Could not compute '{clean_expr}': {exc}"
