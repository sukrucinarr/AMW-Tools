# Structure verifier for ensuring proposer correctness
# Parses <structure> annotations and symbolically verifies the answer

import json
import re
from typing import Optional, Tuple


def extract_structure(text: str) -> Optional[str]:
    """Extract <structure>...</structure> JSON from proposer output."""
    match = re.search(r"<structure>(.*?)</structure>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return None


def parse_structure(structure_json: str) -> Tuple[Optional[dict], str]:
    """
    Parse structure JSON, returning None if invalid.
    
    Returns:
        (structure_dict, error_reason): Parsed structure or None with error reason
    """
    try:
        s = json.loads(structure_json)
        # Validate required fields
        if "values" not in s or "ops" not in s or "result" not in s:
            return None, "missing_required_fields"
        if not isinstance(s["values"], list) or not isinstance(s["ops"], list):
            return None, "invalid_field_types"
        
        # Validate all values are non-negative (prevents double-negative bugs)
        # The operation (+/-) should determine sign, not the value itself
        for v in s["values"]:
            try:
                if float(v) < 0:
                    return None, "negative_value_not_allowed"
            except (TypeError, ValueError):
                return None, "non_numeric_value"
        
        # Validate operations are valid
        valid_ops = {"+", "-", "*", "×", "/", "÷"}
        for op in s["ops"]:
            if op not in valid_ops:
                return None, f"invalid_operation_{op}"
        
        return s, "ok"
    except (json.JSONDecodeError, TypeError) as e:
        return None, f"json_parse_error"


def compute_from_structure(structure: dict) -> Optional[float]:
    """
    Compute result by applying operations to values.
    
    Supports linear chain: values[0] op[0] values[1] op[1] values[2] ...
    Operations are applied left-to-right (no precedence).
    
    Returns None if computation fails.
    """
    try:
        values = structure["values"]
        ops = structure["ops"]
        
        if len(values) == 0:
            return None
        if len(ops) != len(values) - 1:
            return None
        
        result = float(values[0])
        for i, op in enumerate(ops):
            v = float(values[i + 1])
            if op == "+":
                result = result + v
            elif op == "-":
                result = result - v
            elif op == "*" or op == "×":
                result = result * v
            elif op == "/" or op == "÷":
                if v == 0:
                    return None  # Division by zero
                result = result / v
            else:
                return None  # Unknown operation
        
        return result
    except (IndexError, TypeError, ValueError):
        return None


def verify_structure(text: str, stated_answer: str, tolerance: float = 1e-6) -> Tuple[bool, str]:
    """
    Verify that the structure annotation matches the stated answer.
    
    Args:
        text: Full proposer output containing <structure>...</structure>
        stated_answer: The answer extracted from \\boxed{...}
        tolerance: Floating point comparison tolerance
    
    Returns:
        (is_valid, reason): Whether verification passed and why
    """
    # Extract structure
    structure_json = extract_structure(text)
    if structure_json is None:
        return False, "no_structure"
    
    # Parse structure
    structure, parse_error = parse_structure(structure_json)
    if structure is None:
        return False, parse_error
    
    # Compute result
    computed = compute_from_structure(structure)
    if computed is None:
        return False, "computation_failed"
    
    # Parse stated result from structure
    stated_in_structure = structure.get("result")
    if stated_in_structure is None:
        return False, "no_result_in_structure"
    
    try:
        stated_in_structure = float(stated_in_structure)
    except (TypeError, ValueError):
        return False, "invalid_result_type"
    
    # Verify: computed must match stated_in_structure
    if abs(computed - stated_in_structure) > tolerance:
        return False, f"mismatch_computed_{computed}_vs_stated_{stated_in_structure}"
    
    # Also verify stated_answer from \boxed matches structure result
    try:
        boxed_answer = float(stated_answer)
        if abs(boxed_answer - stated_in_structure) > tolerance:
            return False, f"boxed_mismatch_{boxed_answer}_vs_structure_{stated_in_structure}"
    except (TypeError, ValueError):
        # If boxed answer isn't numeric, we can't verify numerically
        # Just check string equality
        if str(stated_in_structure) != stated_answer.strip():
            return False, "boxed_string_mismatch"
    
    return True, "valid"


# For testing
if __name__ == "__main__":
    # Test cases
    test_cases = [
        # Valid case
        (
            '<question>A has 15, B has 22, C takes 8. How many left?</question>\n\\boxed{29}\n<structure>{"values": [15, 22, 8], "ops": ["+", "-"], "result": 29}</structure>',
            "29",
            True
        ),
        # Mismatch
        (
            '<question>Test</question>\n\\boxed{30}\n<structure>{"values": [15, 22, 8], "ops": ["+", "-"], "result": 29}</structure>',
            "30",
            False
        ),
        # Missing structure
        (
            '<question>Test</question>\n\\boxed{29}',
            "29",
            False
        ),
        # Invalid JSON
        (
            '<question>Test</question>\n\\boxed{29}\n<structure>not json</structure>',
            "29",
            False
        ),
    ]
    
    for text, answer, expected in test_cases:
        valid, reason = verify_structure(text, answer)
        status = "PASS" if valid == expected else "FAIL"
        print(f"{status}: expected={expected}, got={valid}, reason={reason}")
