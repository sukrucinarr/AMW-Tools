#!/bin/bash
# Experiment 07 runs, in process on PyTorch MPS through basal v2.0.0's EagerBackend (one model at a time, sequential).
# usage: PY=~/basal2-env/bin/python bash run_local.sh mini 4.5B max omni-mini omni-max
#        RULES=1 also runs the 99 rule items (facts:auto, rule in state, both) and the rule-change items
set -e
cd "$(dirname "$0")"
PY=${PY:-$HOME/basal2-env/bin/python}
for m in "$@"; do
  case $m in
    mini) id=Remek/basal-2.0-mini; tag=basal-2.0-mini ;;
    4.5B) id=Remek/basal-2.0-4.5B; tag=basal-2.0-4.5B ;;
    max) id=Remek/basal-2.0-max; tag=basal-2.0-max ;;
    omni-mini) id=Remek/basal-omni-1.0-mini; tag=basal-omni-1.0-mini ;;
    omni-max) id=Remek/basal-omni-1.0-max; tag=basal-omni-1.0-max ;;
  esac
  PRE=${PRE:-raw}
  if [ -z "$RULES_ONLY" ]; then
    $PY run_basal2.py --model $id --set e03 --out ${PRE}_${tag}_e03.jsonl > log_${PRE}_${tag}_e03.txt 2>&1
    $PY run_basal2.py --model $id --set e04 --out ${PRE}_${tag}_e04.jsonl > log_${PRE}_${tag}_e04.txt 2>&1
  fi
  if [ -n "$RULES" ] || [ -n "$RULES_ONLY" ]; then
    $PY run_basal2.py --model $id --set rules99 --facts auto --out raw_${tag}_rules99_facts.jsonl > log_${tag}_rules99_facts.txt 2>&1
    $PY run_basal2.py --model $id --set rules99 --rule-in-state --out raw_${tag}_rules99_ris.jsonl > log_${tag}_rules99_ris.txt 2>&1
    $PY run_basal2.py --model $id --set rules99 --rule-in-state --facts auto --out raw_${tag}_rules99_ris_facts.jsonl > log_${tag}_rules99_ris_facts.txt 2>&1
    for v in orig changed; do
      $PY run_basal2.py --model $id --set rc_$v --out raw_${tag}_rc_$v.jsonl > log_${tag}_rc_$v.txt 2>&1
      $PY run_basal2.py --model $id --set rc_$v --rule-in-state --facts auto --out raw_${tag}_rc_${v}_ris_facts.jsonl > log_${tag}_rc_${v}_ris_facts.txt 2>&1
    done
  fi
  echo "done $m $(date -u +%H:%M:%S)"
done
