"""
DAG-based Structure Evaluator

Evaluates computation structures where the LLM generates a DAG of variable
assignments, and we compute the answer. No LLM math required.

Structure format:
{
    "vars": {
        "var_name": value_or_expression,
        ...
    },
    "query": "variable_to_solve_for"
}

Where:
- Each variable is either a NUMBER or an EXPRESSION referencing earlier variables
- Expressions can use: +, -, *, /, parentheses
- Variables must be defined in topological order (earlier vars first)
- The "query" must be a defined variable

Example:
{
    "vars": {
        "trays": 5,
        "cupcakes_per_tray": 12,
        "initial_total": "trays * cupcakes_per_tray",
        "sold": 18,
        "remaining": "initial_total - sold"
    },
    "query": "remaining"
}
→ Answer: 42
"""

import ast
import operator
import re
import json
from typing import Tuple, Optional, Dict, Any, Union


# Safe operators for evaluation
SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def _eval_node(node: ast.AST) -> float:
    """Recursively evaluate an AST node with only safe operations."""
    if isinstance(node, ast.Num):  # Python 3.7 compatibility
        return node.n
    elif isinstance(node, ast.Constant):  # Python 3.8+
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"Unsupported constant type: {type(node.value)}")
    elif isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        op_func = SAFE_OPS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"Unsupported binary operation: {type(node.op).__name__}")
        # Check for division by zero
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ValueError("Division by zero")
        return op_func(left, right)
    elif isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand)
        if isinstance(node.op, ast.USub):
            return -operand
        elif isinstance(node.op, ast.UAdd):
            return operand
        raise ValueError(f"Unsupported unary operation: {type(node.op).__name__}")
    elif isinstance(node, ast.Expression):
        return _eval_node(node.body)
    else:
        raise ValueError(f"Unsupported AST node type: {type(node).__name__}")


def safe_eval_expr(expr: str, env: Dict[str, float]) -> float:
    """
    Safely evaluate a mathematical expression with variable substitution.
    
    Args:
        expr: Mathematical expression string (e.g., "a + b * 2")
        env: Dictionary of variable names to their float values
    
    Returns:
        The computed float result
    
    Raises:
        ValueError: If expression is invalid or uses unsupported operations
    """
    # Substitute variables with their values
    # Sort by length (longest first) to avoid partial replacements
    for var_name in sorted(env.keys(), key=len, reverse=True):
        # Use word boundaries to avoid partial matches
        expr = re.sub(rf'\b{re.escape(var_name)}\b', str(env[var_name]), expr)
    
    # Parse the expression
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError as e:
        raise ValueError(f"Invalid expression syntax: {e}")
    
    # Evaluate safely
    return _eval_node(tree)


def validate_structure(structure: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Validate that a structure is well-formed.
    
    Returns:
        (is_valid, error_reason)
    """
    if not isinstance(structure, dict):
        return False, "structure_not_dict"
    
    if "vars" not in structure:
        return False, "missing_vars"
    
    if "query" not in structure:
        return False, "missing_query"
    
    vars_def = structure["vars"]
    query = structure["query"]
    
    if not isinstance(vars_def, dict):
        return False, "vars_not_dict"
    
    if not isinstance(query, str):
        return False, "query_not_string"
    
    if query not in vars_def:
        return False, f"query_var_not_defined: {query}"
    
    # Check that all variables are valid
    defined_vars = set()
    for var_name, var_value in vars_def.items():
        # Validate variable name (alphanumeric + underscore)
        if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', var_name):
            return False, f"invalid_var_name: {var_name}"
        
        if isinstance(var_value, (int, float)):
            # Direct value - must be non-negative for realistic problems
            if var_value < 0:
                return False, f"negative_value: {var_name}={var_value}"
            defined_vars.add(var_name)
        elif isinstance(var_value, str):
            # Expression - check that all referenced vars are already defined
            # Extract variable references from expression
            # This is a simple heuristic - find all word tokens
            tokens = re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', var_value)
            for token in tokens:
                if token not in defined_vars:
                    return False, f"undefined_var_reference: {token} in {var_name}"
            defined_vars.add(var_name)
        else:
            return False, f"invalid_var_type: {var_name} is {type(var_value).__name__}"
    
    return True, "ok"


def evaluate_structure(structure: Dict[str, Any]) -> Tuple[bool, Optional[float], str]:
    """
    Evaluate a computation structure and return the answer.
    
    Args:
        structure: The computation structure dict
    
    Returns:
        (is_valid, answer, reason)
        - is_valid: True if structure could be evaluated
        - answer: The computed answer (None if invalid)
        - reason: "ok" or error description
    """
    # First validate
    is_valid, reason = validate_structure(structure)
    if not is_valid:
        return False, None, reason
    
    vars_def = structure["vars"]
    query = structure["query"]
    
    # Evaluate in order
    env: Dict[str, float] = {}
    
    for var_name, var_value in vars_def.items():
        try:
            if isinstance(var_value, (int, float)):
                env[var_name] = float(var_value)
            else:
                # Expression
                result = safe_eval_expr(var_value, env)
                
                # Check for valid result
                if result is None:
                    return False, None, f"null_result: {var_name}"
                if not isinstance(result, (int, float)):
                    return False, None, f"non_numeric_result: {var_name}"
                if result != result:  # NaN check
                    return False, None, f"nan_result: {var_name}"
                if abs(result) == float('inf'):
                    return False, None, f"infinite_result: {var_name}"
                
                env[var_name] = result
                
        except ValueError as e:
            return False, None, f"eval_error_{var_name}: {e}"
        except Exception as e:
            return False, None, f"unexpected_error_{var_name}: {e}"
    
    # Get the query result
    answer = env[query]
    
    # Round to int if very close to integer
    if abs(answer - round(answer)) < 1e-9:
        answer = int(round(answer))
    
    return True, answer, "ok"


def extract_dag_structure(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract DAG structure from proposer output.
    
    Looks for <structure>...</structure> tags containing JSON.
    """
    match = re.search(r'<structure>(.*?)</structure>', text, re.DOTALL)
    if not match:
        return None
    
    structure_json = match.group(1).strip()
    
    try:
        return json.loads(structure_json)
    except json.JSONDecodeError:
        return None


def verify_and_compute(text: str) -> Tuple[bool, Optional[float], str]:
    """
    Extract structure from text, validate, and compute answer.
    
    Args:
        text: Full proposer output containing <structure>...</structure>
    
    Returns:
        (is_valid, answer, reason)
    """
    structure = extract_dag_structure(text)
    if structure is None:
        return False, None, "no_structure_found"
    
    return evaluate_structure(structure)


# Complexity metrics for curriculum
def compute_complexity(structure: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compute complexity metrics for a structure.
    
    Returns dict with:
    - num_vars: Number of variables
    - num_computed: Number of computed (non-constant) variables
    - num_ops: Estimated number of operations
    - has_multiplication: Whether * is used
    - has_division: Whether / is used
    - max_depth: Maximum reference chain depth
    """
    if not isinstance(structure, dict) or "vars" not in structure:
        return {"error": "invalid_structure"}
    
    vars_def = structure["vars"]
    
    num_vars = len(vars_def)
    num_computed = 0
    num_ops = 0
    has_multiplication = False
    has_division = False
    
    for var_value in vars_def.values():
        if isinstance(var_value, str):
            num_computed += 1
            # Count operations
            num_ops += var_value.count('+')
            num_ops += var_value.count('-')
            num_ops += var_value.count('*')
            num_ops += var_value.count('/')
            
            if '*' in var_value:
                has_multiplication = True
            if '/' in var_value:
                has_division = True
    
    # Compute max depth (simplified - just count computed vars in chain)
    max_depth = num_computed  # Upper bound
    
    return {
        "num_vars": num_vars,
        "num_computed": num_computed,
        "num_ops": num_ops,
        "has_multiplication": has_multiplication,
        "has_division": has_division,
        "max_depth": max_depth,
    }


# Testing
if __name__ == "__main__":
    # Test cases
    test_structures = [
        # Simple addition
        {
            "vars": {
                "a": 10,
                "b": 5,
                "result": "a + b"
            },
            "query": "result"
        },
        # Multi-step with multiplication
        {
            "vars": {
                "trays": 5,
                "cupcakes_per_tray": 12,
                "initial_total": "trays * cupcakes_per_tray",
                "sold": 18,
                "remaining": "initial_total - sold"
            },
            "query": "remaining"
        },
        # More complex DAG
        {
            "vars": {
                "lions_zoo_a": 15,
                "lions_zoo_b": 22,
                "total_lions": "lions_zoo_a + lions_zoo_b",
                "tigers_zoo_a": 8,
                "tigers_zoo_b": 12,
                "total_tigers": "tigers_zoo_a + tigers_zoo_b",
                "grand_total": "total_lions + total_tigers"
            },
            "query": "grand_total"
        },
        # With division
        {
            "vars": {
                "total_cookies": 48,
                "num_kids": 6,
                "cookies_per_kid": "total_cookies / num_kids",
                "eaten": 2,
                "remaining_per_kid": "cookies_per_kid - eaten"
            },
            "query": "remaining_per_kid"
        },
    ]
    
    print("Testing DAG Evaluator\n" + "=" * 50)
    
    for i, structure in enumerate(test_structures, 1):
        print(f"\nTest {i}:")
        print(f"  Structure: {json.dumps(structure, indent=4)}")
        
        is_valid, answer, reason = evaluate_structure(structure)
        print(f"  Valid: {is_valid}")
        print(f"  Answer: {answer}")
        print(f"  Reason: {reason}")
        
        complexity = compute_complexity(structure)
        print(f"  Complexity: {complexity}")
    
    # Test extraction from text
    print("\n" + "=" * 50)
    print("Testing extraction from text:\n")
    
    sample_text = """
<question>
A farmer has 5 fields with 12 apple trees each. He plants 8 more trees.
How many trees does he have now?
</question>
<structure>
{
    "vars": {
        "fields": 5,
        "trees_per_field": 12,
        "initial": "fields * trees_per_field",
        "planted": 8,
        "total": "initial + planted"
    },
    "query": "total"
}
</structure>
"""
    
    is_valid, answer, reason = verify_and_compute(sample_text)
    print(f"Valid: {is_valid}")
    print(f"Answer: {answer}")
    print(f"Reason: {reason}")
