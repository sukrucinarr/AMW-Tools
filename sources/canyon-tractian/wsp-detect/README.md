# Teaching a detector a new object by writing its weights by hand

YOLOv8n knows 80 COCO classes. This repo gives it an 81st class with **no training**: a handful of reference
photos are run through the frozen network once, and the 243 numbers of a new classification row (80 weights + 1
bias at each of the three pyramid scales) are computed in closed form and written into the last layer. The
box-regression branch and the other 80 classes are untouched.

- Write time: **0.6 s** on a laptop CPU (M3), including the forward passes. Plus ~20 s for an optional
  calibration pass over 200 background images.
- Conventional fine-tuning on the *same* photos: 42–120 s on the M3 GPU, and it damages the original 80 classes.

The whole experiment ran overnight on a MacBook, except four "whole pool" training baselines (one H100, about an hour).

## 1. Few photos beat training

![headline](notes/final_graphic.png)

AP50 on held-out images, mean over three random draws of the reference photos, NMS IoU 0.5 for every method
(full table: `notes/photo_count_table.md`, per-run JSON in `runs/`).

| photos | forklift hand (plain / whitened) / fine-tune | tank hand (whitened) / fine-tune | helicopter hand (plain) / fine-tune |
|---|---|---|---|
| 1  | 0.22 / 0.32 / 0.12 | 0.55 / 0.03 | 0.76 / 0.15 |
| 2  | 0.45 / 0.34 / 0.18 | 0.50 / 0.07 | 0.74 / 0.10 |
| 3  | 0.49 / 0.36 / 0.26 | 0.52 / 0.14 | 0.74 / 0.17 |
| 5  | 0.49 / 0.54 / 0.47 | 0.51 / 0.23 | 0.77 / 0.41 |
| 10 | 0.61 / 0.65 / 0.66 | 0.47 / 0.32 | 0.76 / 0.69 |
| 30 | 0.64 / 0.67 / 0.84 | 0.44 / 0.29 | 0.56 / 0.78 |
| whole pool, trained | 0.92 (295 photos) | 0.33 (47 photos) | 0.85 (135 photos) |

- **1 to 5 photos: the hand-written row wins by a wide margin.** One photo of a helicopter gives AP50 0.76; training
  on that photo gives 0.15. One photo of a tank: 0.55 vs 0.03.
- **5 to 10 photos: parity.** Training catches up where the single-row ceiling sits (0.65–0.77 depending on object).
- **Beyond 10: training keeps climbing, the hand-written row does not.** It is one linear row on frozen features; its
  ceiling is the feature space, not the data.
- **Tank:** the held-out set is 126 tank photos mixed with 300 trucks, buses and vans. Training on all 47 pool photos
  overfits (0.33); the whitened row from a single photo gets 0.55.

## 2. Nothing is forgotten

![forgetting](notes/final_graphic_forgetting.png)

COCO val mAP50-95 over the original 80 classes (stock yolov8n = 0.368). The hand-written model stays at 0.368 at
every photo count, because every weight except the 243 new ones is bit-identical. Fine-tuning with a new class head
forgets most of what the detector knew (`notes/forgetting_table.md`, `runs/coco_forget.json`):

| photos | fine-tune forklift / tank / helicopter | hand-written (any object) |
|---|---|---|
| 2  | 0.320 / 0.318 / 0.267 | 0.368 |
| 10 | 0.265 / 0.274 / 0.224 | 0.368 |
| 30 | 0.137 / 0.151 / 0.064 | 0.368 |

## The recipe

1. **Forward passes.** k reference photos with boxes, plus 50 random COCO val images used as generic background (no
   labels needed). Letterbox to 640. Hook the input of the final 1×1 classification conv at each scale (80-d
   post-SiLU features, one per grid cell).
2. **Cell ownership.** A box is "positive" at the scale whose stride range covers its size (overlapping ranges:
   stride 8 owns < 128 px, 16 owns 32–256, 32 owns ≥ 64), inner 70 % of the box only. Everything outside a one-cell
   halo is background.
3. **Direction.** `plain`: mean(object cells) − mean(background cells). `whitened`: the same vector multiplied by the
   inverse background covariance, ridge = 1 × mean variance. Unit-normalised.
4. **Scale and bias** from a two-point rule on the 1-D projection (object median → logit +2, background → −2/−6).
5. **Write** the row as class 80 at each scale (zeros + bias −20 at scales that own no reference cells). Save as an
   ordinary ultralytics checkpoint, loadable with `YOLO(path)`.
6. **Calibrate for deployment** (`src/recalib.py`). Step 4 works on cells; a detector is judged per box and per image.
   Keeping the direction fixed, rescale so the median per-box max logit on the references is +2 and the 95th
   percentile of the per-image max over 200 background images is −1. Ranking within the class is unchanged.

Step 6 matters in practice. Without it the new row fires on unrelated scenes; with it, it is cleaner than training:

| model | COCO images with a false new-class box (conf ≥ 0.5) | AP50 on its holdout |
|---|---|---|
| forklift, 10 photos, uncalibrated → calibrated | 79 % → 5 % | 0.66 → 0.64 |
| tank, 1 photo, uncalibrated → calibrated | 29 % → 2 % | 0.59 → 0.59 |
| helicopter, 10 photos, uncalibrated → calibrated | 25 % → 1.5 % | 0.74 → 0.74 |
| fine-tune, 10 photos (forklift / tank / helicopter) | 15 % / 17 % / 10 % | |

The cost is small except for the plain forklift rows, which lose 0.03–0.10 AP50 at 4+ photos (once their logits are
lowered, the stock "truck" class wins some contested anchors). All charts above use the calibrated rows. The
uncalibrated numbers are kept in `runs/reeval_iou05.json` and `notes/photo_count_chart_uncal.png`.

The recipe (ridge, background count, ownership ranges) was chosen on forklift and tank, then validated once on
helicopter, which it had never seen.

Why one photo is enough for a helicopter: the written row is 0.51 cosine-similar to the stock "airplane" row (stride
32) and under 0.07 to anything else. Tank (truck 0.45, train 0.40, boat 0.40) and forklift (truck 0.65, bus 0.45)
borrow from a cluster of vehicle classes and need a few more photos.

## Limitations worth knowing

- **One linear row has a ceiling** (0.65–0.77 AP50 here). Raising it needs more than the last layer; see the negative
  results below.
- **The row inherits its neighbour's confusions.** Because the helicopter row is "airplane plus a correction", it also
  labels most COCO airplanes "helicopter" (the fine-tuned model does the same, and additionally loses the airplane
  class; the hand-written model keeps airplane's own scores bit-identical). The helicopter holdout's negatives are
  mostly birds and kites, so its AP50 does not measure this. `runs/airplane_confusion.json` has the numbers.
- **Small objects do not work.** See drone below.
- **Reference quality matters at k = 1.** The forklift result ranges 0.06–0.57 depending on which photo is drawn.

## Negative results

- **Drone (small dark object against sky, DUT Anti-UAV).** Hand-written row from 10 photos: AP50 0.43–0.47 at 1280
  input. The row learns "dark compact thing on bright sky" and fires on rotors, lamp posts and leaf clusters. Full
  fine-tune on 5,200 photos: 0.94. The method reads what is *inside* the box; a 14 px object has nothing inside.
- **Level-2 edit** (borrow a channel one layer earlier, write a 3×3 centre-minus-surround kernel): AP50 0.003.
- **Level-3 edit** (k-means prototypes written into K borrowed channels of the middle conv): AP50 0.20. The earlier
  layer is less linearly separable (AUROC 0.95 vs 0.99) and SiLU is non-monotonic below −1.28.
- **Logistic regression on the same cells** (a trained version of the same 243 numbers) scored *worse* than the
  mean-difference row (0.32 from 295 photos vs 0.66 from 10): per-cell cross-entropy is the wrong objective for AP.

Code for these is in `src/negative_results/`.

## Datasets

| object | pool (references drawn from) | held-out | source |
|---|---|---|---|
| forklift | 295 | 126 | [keremberke/forklift-object-detection](https://huggingface.co/datasets/keremberke/forklift-object-detection), CC BY 4.0, a mirror of the Roboflow "Forklift Dataset" by Mohamed Traore |
| tank | 47 | 126 tank + 300 truck/bus/van | Open Images V7, CC BY 2.0 photos (`data/lists/open_images_attribution.csv`) |
| helicopter | 135 | 385 helicopter + 300 airplane/bird/kite | Open Images V7, as above |
| background | | | COCO val2017 (images only, no labels used for the write) |

Images are not redistributed here. `python src/prepare_data.py` downloads them from the sources above using the id
lists in `data/lists/`; the YOLO label files ship in `data/<object>_yolo/labels/`.

Baselines: `src/ft_fewshot.py` = ultralytics train on the same k photos, nc=81, 60 epochs, imgsz 640, default
augmentation, evaluated from `last.pt`. "Whole pool" = same recipe on every pool photo.

## Reproduce

```bash
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python src/prepare_data.py                       # datasets + COCO val (a few GB)
# write a class from 1 photo and evaluate it on the holdout
python src/run_write.py --pool data/helicopter_yolo/images/pool --holdout data/helicopter_yolo/holdout.yaml \
    --name helicopter --k 1 --seed 0 --method diff --bg_coco 50 --ridge 1.0 --tag helicopter_diff_k1_s0_bgc50
python src/recalib.py helicopter_diff_k1_s0_bgc50 --holdout data/helicopter_yolo/holdout.yaml
# the fair baseline on the same photo
python src/ft_fewshot.py --pool data/helicopter_yolo/images/pool --holdout data/helicopter_yolo/holdout.yaml --name helicopter --k 1 --seed 0
# full sweeps and figures
bash src/sweep_write.sh; bash src/sweep_ft.sh; python src/reeval.py; python src/reeval_cal.py
python src/chart.py --cal; python src/coco_sweep.py; python src/chart_forget.py
python src/final_graphic.py; python src/final_graphic2.py
```

Ready-made checkpoints in `models/` (`forklift_10photos.pt`, `tank_1photo.pt`, `helicopter_1photo.pt`) load with
`from ultralytics import YOLO; YOLO('models/helicopter_1photo.pt').predict('photo.jpg')`.

## Layout

- `src/wsp.py` the method; `run_write.py` write + evaluate; `recalib.py` deployment calibration; `ft_fewshot.py`
  baseline; `reeval.py`, `reeval_cal.py` uniform re-scoring; `chart.py`, `chart_forget.py` figures; `coco_check.py`,
  `coco_sweep.py`, `fp_rate.py` non-regression and false-positive measurements; `final_graphic.py`,
  `final_graphic2.py` the two figures; `prepare_data.py` datasets.
- `runs/` one JSON per run (references used, row diagnostics, AP50), plus the aggregated re-scores.
- `notes/` figures and tables.

Model: Ultralytics YOLOv8n (AGPL-3.0). The code in this repo is MIT.
