"""Unit and Security Tests for Safe AST Calculator Tool in DocPilot.

Verifies:
1. Valid arithmetic evaluations: addition, subtraction, multiplication, division, power.
2. Decimal floating-point accuracy and integer formatting.
3. Operator precedence and parenthesis grouping.
4. Division by zero handling.
5. Strict security rejection of code execution and injection payloads:
   - __import__('os').system('dir')
   - eval('2+2')
   - open('/etc/passwd')
   - System calls, attribute access, and variable identifiers.
"""

from __future__ import annotations

import pytest
from docpilot.agent.tools import safe_calculate


def test_basic_arithmetic() -> None:
    """Verifies standard arithmetic operations."""
    assert safe_calculate("2 + 2") == "4"
    assert safe_calculate("100 - 35") == "65"
    assert safe_calculate("12 * 12") == "144"
    assert safe_calculate("100 / 4") == "25"
    assert safe_calculate("2 ** 3") == "8"


def test_float_and_financial_percentage_calculations() -> None:
    """Verifies typical SEC financial ratio calculations."""
    # NVIDIA revenue growth formula: (60922 - 26974) / 26974 * 100 = 125.854526...
    res = float(safe_calculate("(60922 - 26974) / 26974 * 100"))
    assert pytest.approx(res, rel=1e-3) == 125.855

    # Gross margin calculation: (30000 - 12000) / 30000 = 0.6
    assert safe_calculate("(30000 - 12000) / 30000") == "0.6"


def test_negative_numbers_and_unary_operators() -> None:
    """Verifies unary plus and minus operations."""
    assert safe_calculate("-5 + 10") == "5"
    assert safe_calculate("-(5 + 10)") == "-15"
    assert safe_calculate("+10 * -2") == "-20"


def test_precedence_and_parentheses() -> None:
    """Verifies standard order of operations (PEMDAS)."""
    assert safe_calculate("2 + 3 * 4") == "14"
    assert safe_calculate("(2 + 3) * 4") == "20"
    assert safe_calculate("10 - 2 ** 3") == "2"


def test_division_by_zero_fails_safely() -> None:
    """Verifies division by zero returns clean error without crashing."""
    res = safe_calculate("100 / 0")
    assert "Division by zero" in res


def test_power_overflow_protection() -> None:
    """Verifies ReDoS prevention against huge exponents."""
    res = safe_calculate("2 ** 1000000")
    assert "exceeds maximum allowed limit" in res


@pytest.mark.parametrize(
    "payload",
    [
        "__import__('os').system('dir')",
        "__import__('sys').exit(1)",
        "eval('2 + 2')",
        "exec('x = 1')",
        "open('data/raw/manifest.json').read()",
        "globals()",
        "locals()",
        "print('malicious')",
        "os.environ",
        "lambda x: x + 1",
        "import math",
        "[x for x in range(10)]",
        "{'a': 1}",
    ],
)
def test_malicious_code_injection_rejected(payload: str) -> None:
    """Verifies that all non-arithmetic and injection strings are safely rejected."""
    result = safe_calculate(payload)
    assert ("Security Error" in result) or ("Calculation Error" in result)
