#!/bin/zsh
cd "$(dirname "$0")/.."
while pgrep -f "queue_heli.sh|sweep_ft.sh|sweep_write.sh|queue_k1ft.sh" > /dev/null; do sleep 60; done
.venv/bin/python src/reeval.py 2>&1 | grep -E "^(forklift|tank|helicopter|REEVAL)" > runs/reeval.log
