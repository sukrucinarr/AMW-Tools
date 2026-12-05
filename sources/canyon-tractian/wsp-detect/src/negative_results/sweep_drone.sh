#!/bin/zsh
cd "$(dirname "$0")/../.."
for band in "8 60" "40 160"; do set -- ${=band}; for k in 3 5 10 20; do for s in 0 1 2; do
  .venv/bin/python src/run_drone.py --k $k --method diff --wmin $1 --wmax $2 --seed $s --n_eval 2600 --device mps --tag "sw_b$1-$2_k${k}_s$s" 2>&1 | grep '^{'
done; done; done
echo SWEEP_DONE
