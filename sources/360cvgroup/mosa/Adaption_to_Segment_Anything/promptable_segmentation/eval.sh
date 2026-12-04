export DETECTRON2_DATASETS=/PATH/TO/YOUR/DATASETS
CUDA_VISIBLE_DEVICES=0,1,2,3 python3 -u train_net.py \
    --eval_only \
    --num-gpus 4 \
    --config-file configs/semantic_sam_only_sa-1b_swinT.yaml \
    COCO.TEST.BATCH_SIZE_TOTAL=4 \
    MODEL.WEIGHTS=../../checkpoints/promptable_segmentation.pth \
    OUTPUT_DIR=eval_output