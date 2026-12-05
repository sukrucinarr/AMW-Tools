#!/bin/bash
# Recalibrate every hand-written sweep model (seed 0 first so the COCO sweep can proceed), re-score AP50 at NMS iou 0.5.
cd "$(dirname "$0")/.."
for s in 0 1 2; do for obj in forklift tank helicopter; do for meth in diff lda; do for k in 1 2 3 4 5 8 10 15 30; do
  t=${obj}_${meth}_k${k}_s${s}_bgc50
  [ -f runs/$t.pt ] || continue; [ -f runs/${t}_cal.json ] && continue
  .venv/bin/python src/recalib.py $t --fp_images 0 --no_before --holdout "" 2>&1 | grep '^{"tag'
done; done; done; done
echo RECAL_DONE
