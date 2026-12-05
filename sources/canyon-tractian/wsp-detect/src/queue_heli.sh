#!/bin/zsh
cd "$(dirname "$0")/.."
while pgrep -f sweep_write.sh > /dev/null; do sleep 30; done
./src/sweep_write.sh helicopter >> runs/sweep_write.log 2>&1
while pgrep -f sweep_ft.sh > /dev/null; do sleep 30; done
for k in 2 3 4 5 8 10 15 30; do for s in 0 1 2; do
  [ -f runs/helicopter_ft_k${k}_s${s}_e60_f0.json ] && continue
  .venv/bin/python src/ft_fewshot.py --pool data/helicopter_yolo/images/pool --holdout data/helicopter_yolo/holdout.yaml --name helicopter --k $k --seed $s --epochs 60 2>&1 | grep '^{' >> runs/sweep_ft.log
done; done
echo HELI_QUEUE_DONE >> runs/sweep_ft.log
