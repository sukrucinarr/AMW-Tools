#!/bin/bash
# test_isolation.sh - Verify Firejail network isolation is working
#
# Expected results:
# - Native Linux: curl should fail with "Network is unreachable"
# - WSL2: curl will SUCCEED (Firejail broken on WSL2)

set -euo pipefail

echo "=== Firejail Network Isolation Test ==="
echo ""

# Check environment
if grep -qi microsoft /proc/version 2>/dev/null; then
    echo "Environment: WSL2 (Firejail will NOT work correctly)"
    EXPECTED_RESULT="FAIL (WSL2 breaks firejail)"
else
    echo "Environment: Native Linux"
    EXPECTED_RESULT="PASS"
fi
echo ""

# Check firejail installed
if ! command -v firejail &> /dev/null; then
    echo "ERROR: firejail not installed"
    echo "Install with: sudo apt install firejail"
    exit 1
fi

echo "Testing: firejail --net=none curl https://example.com"
echo ""

# Run test
set +e
OUTPUT=$(firejail --net=none --noprofile --quiet curl -s --max-time 5 https://example.com 2>&1)
EXIT_CODE=$?
set -e

# Check result
if echo "$OUTPUT" | grep -qi "html"; then
    echo "RESULT: BROKEN - Network access succeeded!"
    echo "Firejail did not block the network request."
    echo ""
    echo "Response received:"
    echo "$OUTPUT" | head -5
    echo "..."
    exit 1
elif [ $EXIT_CODE -eq 0 ]; then
    echo "RESULT: BROKEN - Command succeeded but no HTML"
    echo "Output: $OUTPUT"
    exit 1
else
    echo "RESULT: WORKING - Network access blocked"
    echo "Exit code: $EXIT_CODE"
    echo "Error: $OUTPUT"
    exit 0
fi
