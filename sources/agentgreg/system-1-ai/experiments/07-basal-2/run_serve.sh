#!/bin/bash
# Latency with basal-serve v2.0.0 on this Mac: starts a server, runs run_serve.py on e03 and e04, stops it.
# Environment: uv venv --python 3.12 ~/basal2-env &&
#   uv pip install --python ~/basal2-env/bin/python "basal[mlx] @ https://github.com/rkinas/basal/archive/refs/tags/v2.0.0.tar.gz"
# usage: bash run_serve.sh <hf repo> <mode> <tag> [extra basal-serve args]   (we pass --orders 2, as in the main runs)
set -e
cd "$(dirname "$0")"
REPO=$1; MODE=$2; TAG=$3; shift 3
export PORT=${PORT:-8000}
ENV=${BASAL_ENV:-$HOME/basal2-env}
if curl -sf http://127.0.0.1:$PORT/health > /dev/null; then echo "port $PORT already in use"; exit 1; fi
$ENV/bin/basal-serve --model "$REPO" --mode "$MODE" --port $PORT --host 127.0.0.1 "$@" > log_serve_${MODE}_${TAG}.txt 2>&1 &
SRV=$!
trap "kill $SRV 2>/dev/null; wait $SRV 2>/dev/null || true" EXIT
for i in $(seq 1 900); do
  curl -sf http://127.0.0.1:$PORT/health > /dev/null && break
  kill -0 $SRV 2>/dev/null || { echo "server died"; tail -20 log_serve_${MODE}_${TAG}.txt; exit 1; }
  sleep 1
done
for s in e03 e04; do
  $ENV/bin/python run_serve.py --set $s --label "$TAG ($REPO, basal-serve --mode $MODE $*)" \
    --out raw_serve_${MODE}_${TAG}_${s}.jsonl > log_serve_${MODE}_${TAG}_${s}.txt 2>&1
done
echo "done $TAG $MODE $(date -u +%H:%M:%S)"
