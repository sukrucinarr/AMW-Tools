#!/bin/zsh
# hand-written row sweep: k x 3 seeds x 2 recipes (lda ridge 1 = pre-registered; diff = simplest) x objects
cd "$(dirname "$0")/.."
for ds in $@; do for M in lda diff; do for k in 2 3 4 5 8 10 15 30; do for s in 0 1 2; do
  tag=${ds}_${M}_k${k}_s${s}_bgc50; [ -f runs/$tag.json ] && continue
  .venv/bin/python src/run_write.py --pool data/${ds}_yolo/images/pool --holdout data/${ds}_yolo/holdout.yaml --name $ds --k $k --seed $s --imgsz 640 --bg_coco 50 --method $M --ridge 1 --tag $tag 2>&1 | grep '^{'
done; done; done; done
echo WRITE_SWEEP_DONE
