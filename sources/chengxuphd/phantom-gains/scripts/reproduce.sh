#!/usr/bin/env bash
# Recompute every number, table and figure in the paper from the released records.
# No API access, GPU or network required.
set -euo pipefail
cd "$(dirname "$0")/.."

# Set SKIP_INSTALL=1 if the dependencies are already in the environment.
[ -n "${SKIP_INSTALL:-}" ] || python -m pip install -q -e ".[analysis,dev]"

echo "== tests =="
pytest tests/ -q

echo
echo "== cross-method ledger, every count against its noise floor =="
python -m ledger.compare

echo
echo "== bootstrap intervals over problems =="
python -m ledger.uncertainty --runs star-hbl,ttrl-hbl

echo
echo "== analysis: the cached results every figure and table is read from =="
python analysis/cache_build.py
for stage in nulls expansion_test ladder robustness probes sensitivity rl_seeds; do
  echo "-- $stage"
  python "analysis/$stage.py" > /dev/null
done

echo
echo "== tables (LaTeX, as they appear in the paper) =="
python analysis/make_tables.py
python analysis/make_tables_exacttest.py
python analysis/table_compute.py

echo
echo "== figures =="
for f in analysis/fig*.py; do python "$f"; done

echo
echo "Done. Figures in figures/, tables in analysis/tables/, cached results in analysis/cache/."
