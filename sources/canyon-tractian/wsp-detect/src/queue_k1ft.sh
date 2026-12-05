#!/bin/zsh
cd "$(dirname "$0")/.."
while pgrep -f "queue_heli.sh|sweep_ft.sh" > /dev/null; do sleep 60; done
for ds in forklift tank helicopter; do for s in 0 1 2; do
  [ -f runs/${ds}_ft_k1_s${s}_e60_f0.json ] && continue
  .venv/bin/python src/ft_fewshot.py --pool data/${ds}_yolo/images/pool --holdout data/${ds}_yolo/holdout.yaml --name $ds --k 1 --seed $s --epochs 60 2>&1 | grep '^{' >> runs/sweep_ft.log
done; done
echo K1_FT_DONE >> runs/sweep_ft.log
