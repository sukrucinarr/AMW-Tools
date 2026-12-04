#!/bin/bash
# Test OPA policies for agent actions

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check OPA is installed
command -v opa >/dev/null 2>&1 || { echo "ERROR: OPA not installed. See README."; exit 1; }

set -e

PASS=0
FAIL=0

test_policy() {
    local name="$1"
    local input="$2"
    local expected_pattern="$3"

    echo -e "\n$name"
    RESULT=$(echo "$input" | \
        opa eval -d agent_policies.rego -I "data.agent.policy.decision" --format=pretty 2>/dev/null)
    echo "$RESULT"

    if echo "$RESULT" | grep -q "$expected_pattern"; then
        echo "✓ PASS"
        ((++PASS))
    else
        echo "✗ FAIL: Expected pattern '$expected_pattern' not found"
        ((++FAIL))
    fi
}

echo "=== Testing OPA Policies ==="

# Test 1: Reader reading public file (should allow)
test_policy "Test 1: Reader reading public file" \
    '{"agent_role": "reader", "action": "read", "tool": "read_file", "resource": "/docs/readme.md"}' \
    '"allowed": true'

# Test 2: Reader trying to write (should deny - reader doesn't have write_file)
test_policy "Test 2: Reader trying to write" \
    '{"agent_role": "reader", "action": "write", "tool": "write_file", "resource": "/docs/readme.md"}' \
    '"allowed": false'

# Test 3: Writer accessing credentials (should require approval)
test_policy "Test 3: Writer accessing credentials" \
    '{"agent_role": "writer", "action": "read", "tool": "read_file", "resource": "/config/credentials.json"}' \
    '"requires_approval": true'

# Test 4: Admin with approval for production (should allow with approval)
test_policy "Test 4: Admin with approval for production" \
    '{"agent_role": "admin", "action": "write", "tool": "write_file", "resource": "/production/config.yaml", "has_approval": true}' \
    '"requires_approval": true'

# Test 5: Unknown role (should deny)
test_policy "Test 5: Unknown role" \
    '{"agent_role": "hacker", "action": "read", "tool": "read_file", "resource": "/docs/readme.md"}' \
    '"denied": true'

echo -e "\n=== Results: $PASS passed, $FAIL failed ==="

if [ $FAIL -gt 0 ]; then
    exit 1
fi
