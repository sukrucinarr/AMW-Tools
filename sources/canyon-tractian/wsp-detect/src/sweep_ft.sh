#!/bin/zsh
# fair baseline sweep: conventional fine-tune on the same k photos, 3 seeds, both objects
cd "$(dirname "$0")/.."
for ds in forklift tank; do for k in 2 3 4 5 8 10 15 30; do for s in 0 1 2; do
  [ -f runs/${ds}_ft_k${k}_s${s}_e60_f0.json ] && continue
  .venv/bin/python src/ft_fewshot.py --pool data/${ds}_yolo/images/pool --holdout data/${ds}_yolo/holdout.yaml --name $ds --k $k --seed $s --epochs 60 2>&1 | grep '^{'
done; done; done
echo FT_SWEEP_DONE
