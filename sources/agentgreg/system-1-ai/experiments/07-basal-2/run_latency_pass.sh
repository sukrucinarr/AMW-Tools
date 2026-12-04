#!/bin/bash
# Latency pass of experiment 07: every latency-bearing run, one after another, with nothing else on the GPU.
# A watcher logs (every 2 s) any other model process on the machine to log_gpu_watch.txt.
# In-process runs repeat the accuracy runs (deterministic; analyze.py checks the predictions are identical).
# usage: bash run_latency_pass.sh mini 4.5B max omni-mini omni-max
# basal-omni (Gemma 4) has only --mode eager in basal v2.0.0 (no mps / MLX / GGUF yet), served here on --device mps
set -e
cd "$(dirname "$0")"
PY=${PY:-$HOME/basal2-env/bin/python}
(
  while true; do
    ps axo pid,command | grep -E "basal-serve|run_basal|mlx_lm|run_serve.py|llama|ollama|hf download" \
      | grep -v -E "grep|run_latency_pass" | grep -v -e "--port 8000" -e "--out lat_basal-" -e "--label basal-" \
      | sed "s/^/$(date -u +%H:%M:%S) /" >> log_gpu_watch.txt || true
    sleep 2
  done
) &
WATCH=$!
trap "kill $WATCH 2>/dev/null || true" EXIT
wait_port() { until ! curl -sf http://127.0.0.1:8000/health > /dev/null; do sleep 1; done; sleep 2; }
step() { echo "start $* $(date -u +%H:%M:%S)" >> log_latency_pass.txt; "$@"; echo "end $* $(date -u +%H:%M:%S)" >> log_latency_pass.txt; }
for m in "$@"; do
  case $m in
    mini) id=Remek/basal-2.0-mini; tag=basal-2.0-mini; mlx="Remek/basal-2.0-mini-MLX-8bit mlx"; smode=mps; sargs="" ;;
    4.5B) id=Remek/basal-2.0-4.5B; tag=basal-2.0-4.5B; mlx="Remek/basal-2.0-4.5B-MLX-8bit mlx"; smode=mps; sargs="" ;;
    max) id=Remek/basal-2.0-max; tag=basal-2.0-max; mlx="Remek/basal-2.0-max mlx-q8"; smode=mps; sargs="" ;;
    omni-mini) id=Remek/basal-omni-1.0-mini; tag=basal-omni-1.0-mini; mlx=""; smode=eager; sargs="--device mps" ;;
    omni-max) id=Remek/basal-omni-1.0-max; tag=basal-omni-1.0-max; mlx=""; smode=eager; sargs="--device mps" ;;
  esac
  for s in e03 e04; do
    step $PY run_basal2.py --model $id --set $s --out lat_${tag}_${s}.jsonl > log_lat_${tag}_${s}.txt 2>&1
  done
  wait_port; step bash run_serve.sh $id $smode $tag --orders 2 $sargs
  if [ -n "$mlx" ]; then wait_port; step bash run_serve.sh $mlx $tag --orders 2; fi
done
echo "ALLDONE $* $(date -u +%H:%M:%S)" >> log_latency_pass.txt
