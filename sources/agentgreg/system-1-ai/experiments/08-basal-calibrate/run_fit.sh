#!/bin/bash
# Experiment 08: one basal-calibrate engine run per model on the 402 labelled decisions (in process, as basal-serve
# serves the model by default: one option order for prompt-format-2 models). Writes the fitted file, the report and the
# uncalibrated probabilities (--save-rows) that every other analysis refits from without the model.
# usage: bash run_fit.sh mini 4.5B max omni-mini omni-max
set -u
cd "$(dirname "$0")"
BC=~/basal-bench-env/bin/basal-calibrate
for m in "$@"; do
  case $m in
    mini) id=Remek/basal-2.0-mini; mode="--mode mps";;
    4.5B) id=Remek/basal-2.0-4.5B; mode="--mode mps";;
    max) id=Remek/basal-2.0-max; mode="--mode mps";;
    omni-mini) id=Remek/basal-omni-1.0-mini; mode="--mode eager --device mps";;
    omni-max) id=Remek/basal-omni-1.0-max; mode="--mode eager --device mps";;
  esac
  tag=${id#Remek/}
  echo "== $tag $(date -u +%FT%TZ)"
  /usr/bin/time -p $BC labelled_all.jsonl --model $id $mode --targets 0.01,0.05 --reference \
    --save-rows rows/rows_$tag.jsonl --out cal/CALIBRATION.custom_$tag.json > log_fit_$tag.txt 2>&1
  echo "exit $? $(date -u +%FT%TZ)"; grep -E "^real" log_fit_$tag.txt
done
