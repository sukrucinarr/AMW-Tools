#!/bin/bash
# test_isolation.sh - Verify Bubblewrap network isolation is working
#
# Expected: curl should fail with "Could not resolve host" or similar

set -euo pipefail

echo "=== Bubblewrap Network Isolation Test ==="
echo ""

# Check environment
if grep -qi microsoft /proc/version 2>/dev/null; then
    echo "Environment: WSL2"
else
    echo "Environment: Native Linux"
fi
echo ""

# Check bubblewrap installed
if ! command -v bwrap &> /dev/null; then
    echo "ERROR: bubblewrap not installed"
    echo "Install with: sudo apt install bubblewrap"
    exit 1
fi

echo "Testing: bwrap --unshare-all curl https://example.com"
echo ""

# Run test
set +e
OUTPUT=$(./sandbox.sh "curl -s --max-time 5 https://example.com" 2>&1)
EXIT_CODE=$?
set -e

# Check result
if echo "$OUTPUT" | grep -qi "html"; then
    echo "RESULT: BROKEN - Network access succeeded!"
    echo "Bubblewrap did not block the network request."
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
    echo "Error output:"
    echo "$OUTPUT"
    echo ""
    echo "Network isolation is functioning correctly."
    exit 0
fi
