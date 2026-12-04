#!/usr/bin/env bash
# Remove everything this project downloaded or created.
#
# This project is built to leave no trace outside its own folder: the virtualenv
# and the model weights both live here, not in ~/.cache. So this script is
# really just a safe, explicit `rm -rf` of the heavy directories, plus a report.
#
#   ./cleanup.sh          show what would be removed
#   ./cleanup.sh --yes    actually remove it

set -euo pipefail
cd "$(dirname "$0")"

TARGETS=(
    ".venv" ".hf_cache" ".cache"
    "calibration.json" "eval/boolq_gaps.json"
    "__pycache__" "ots/__pycache__" "eval/__pycache__" "tests/__pycache__"
    "typesafe_local.egg-info"
)

echo "project: $PWD"
echo

total=0
for target in "${TARGETS[@]}"; do
    if [ -e "$target" ]; then
        size=$(du -sk "$target" | cut -f1)
        total=$((total + size))
        printf "  %-24s %8s MB\n" "$target" "$((size / 1024))"
    fi
done

if [ "$total" -eq 0 ]; then
    echo "  nothing to clean."
    exit 0
fi

echo
printf "  %-24s %8s MB\n" "TOTAL" "$((total / 1024))"
echo

if [ "${1:-}" != "--yes" ]; then
    echo "dry run. re-run with --yes to delete:"
    echo "    ./cleanup.sh --yes"
    echo
    echo "to remove the project entirely, including the code:"
    echo "    rm -rf \"$PWD\""
    exit 0
fi

# Stop a server still holding the model in memory, if one is running.
pkill -f "ots.server" 2>/dev/null || true

for target in "${TARGETS[@]}"; do
    rm -rf "$target"
done

echo "removed. only source files remain:"
du -sh . | cut -f1
echo
echo "nothing was written outside this folder. to remove the rest:"
echo "    rm -rf \"$PWD\""
