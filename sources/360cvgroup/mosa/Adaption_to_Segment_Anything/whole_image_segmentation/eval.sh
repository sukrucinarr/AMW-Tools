export DETECTRON2_DATASETS=/PATH/TO/YOUR/DATASETS
CUDA_VISIBLE_DEVICES=0,1,2,3,4,5,6,7 python3 train_net.py \
  --num-gpus 8 \
  --config-file configs/maskformer2_R50_bs16_8ep.yaml \
  --eval-only \
  MODEL.WEIGHTS ../../checkpoints/whole_image_segmentation.pth \
  SOLVER.IMS_PER_BATCH 1 \
  DATALOADER.NUM_WORKERS 4 \
  OUTPUT_DIR eval_output \
  DATASETS.TEST '("unsam_coco_val",)'
