#!/bin/bash
# sandbox.sh - Run command in Bubblewrap with network isolation
#
# Usage: ./sandbox.sh "command to run"
#
# Works on WSL2 and native Linux.

set -euo pipefail

if [ $# -eq 0 ]; then
    echo "Usage: $0 \"command to run\""
    echo "Example: $0 \"python3 -c 'print(1+1)'\""
    exit 1
fi

COMMAND="$1"
TIMEOUT="${TIMEOUT:-30}"
WORKSPACE="${WORKSPACE:-$(pwd)}"

# Check if bubblewrap is installed
if ! command -v bwrap &> /dev/null; then
    echo "Error: bubblewrap not installed"
    echo "Install with: sudo apt install bubblewrap"
    exit 1
fi

# Run in sandbox with full isolation
# --unshare-all: Isolate all namespaces (including network)
# --die-with-parent: Kill sandbox when this script exits
# --cap-drop ALL: Drop all capabilities
# --ro-bind: Read-only access to system paths
# --symlink: Handle modern Linux where /bin -> /usr/bin
# --tmpfs /tmp: Writable temp directory
# --ro-bind workspace: Read-only access to working directory
timeout "$TIMEOUT" bwrap \
    --unshare-all \
    --die-with-parent \
    --cap-drop ALL \
    --ro-bind /usr /usr \
    --symlink usr/bin /bin \
    --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 \
    --ro-bind-try /etc/resolv.conf /etc/resolv.conf \
    --ro-bind-try /etc/hosts /etc/hosts \
    --ro-bind-try /etc/passwd /etc/passwd \
    --ro-bind-try /etc/group /etc/group \
    --ro-bind-try /etc/ssl /etc/ssl \
    --ro-bind-try /etc/ca-certificates /etc/ca-certificates \
    --proc /proc \
    --dev /dev \
    --tmpfs /tmp \
    --ro-bind "$WORKSPACE" /workspace \
    --chdir /workspace \
    -- /bin/sh -c "$COMMAND"
