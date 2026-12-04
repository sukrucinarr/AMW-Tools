#!/bin/bash
# basal-bench on the Apple M5 Max, measured like the Apple Silicon table of rkinas/basal docs/HARDWARE.md
# (44 bundled examples, reference: bf16 `eager` on MPS), for basal-1.5-mini, basal-1.5 (4.5B) and basal-1.5-max.
# Modes: eager (reference), eager-fp32, mps, mlx, mlx-q8, gguf (Remek's -GGUF Q8_0). A second pass of mps/mlx/gguf
# checks the spread. A watcher logs any other model process every 2 s to log_watch.txt.
# usage: BENCH_ENV=/path/to/env-with-basal[mlx,gguf] bash run_bench.sh
set -e
cd "$(dirname "$0")"
B=$BENCH_ENV/bin/basal-bench
: > log_watch.txt
(
  while true; do
    ps axo pid,command | grep -E "basal-serve|run_basal|run_mlx|mlx_lm|llama|ollama|basal-bench" \
      | grep -v -E "grep|run_bench" | grep -v "$B" | sed "s/^/$(date -u +%H:%M:%S) /" >> log_watch.txt || true
    sleep 2
  done
) &
WATCH=$!
trap "kill $WATCH 2>/dev/null || true" EXIT
gguf() { $BENCH_ENV/bin/python -c "from huggingface_hub import hf_hub_download as d; print(d('Remek/basal-1.5-$1-GGUF', 'basal-1.5-$1-Q8_0.gguf'))"; }
for m in mini 4.5B max; do
  G=$(gguf $m)
  $B --model Remek/basal-1.5-$m --modes eager eager-fp32 mps mlx mlx-q8 gguf --gguf "$G" \
     --out m5max-basal-1.5-$m.json > log_bench_$m.txt 2>&1
  $B --model Remek/basal-1.5-$m --modes eager mps mlx gguf --gguf "$G" \
     --out m5max-basal-1.5-${m}_pass2.json > log_bench_${m}_pass2.txt 2>&1
  echo "done $m $(date -u +%H:%M:%S)"
done
echo ALLDONE
