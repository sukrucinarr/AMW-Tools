#!/bin/bash
# sandbox.sh - Run command in Firejail with network isolation
#
# Usage: ./sandbox.sh "command to run"
#
# WARNING: Does not work on WSL2. Use bubblewrap instead.

set -euo pipefail

if [ $# -eq 0 ]; then
    echo "Usage: $0 \"command to run\""
    echo "Example: $0 \"python3 -c 'print(1+1)'\""
    exit 1
fi

COMMAND="$1"
TIMEOUT="${TIMEOUT:-30}"

# Check if firejail is installed
if ! command -v firejail &> /dev/null; then
    echo "Error: firejail not installed"
    echo "Install with: sudo apt install firejail"
    exit 1
fi

# Warn about WSL2
if grep -qi microsoft /proc/version 2>/dev/null; then
    echo "WARNING: Firejail does not work properly on WSL2!"
    echo "Network isolation will NOT be enforced."
    echo "Use bubblewrap instead: ../bubblewrap/sandbox.sh"
    echo ""
fi

# Run in sandbox
# --net=none: No network access
# --noprofile: Don't use default profile
# --quiet: Suppress firejail messages
# --caps.drop=all: Drop all capabilities
timeout "$TIMEOUT" firejail \
    --net=none \
    --noprofile \
    --quiet \
    --caps.drop=all \
    -- /bin/sh -c "$COMMAND"
