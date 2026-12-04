#!/bin/bash
# Sandbox entrypoint with timeout

set -e

TIMEOUT=${TIMEOUT:-30}

if [ -n "$CODE_TO_RUN" ]; then
    # Write to temp file to avoid shell injection via $CODE_TO_RUN
    printf '%s\n' "$CODE_TO_RUN" > /tmp/code.py
    timeout --signal=KILL $TIMEOUT python /tmp/code.py
    rm -f /tmp/code.py
elif [ -n "$SCRIPT_PATH" ]; then
    timeout --signal=KILL $TIMEOUT python "$SCRIPT_PATH"
else
    exec /bin/bash
fi
