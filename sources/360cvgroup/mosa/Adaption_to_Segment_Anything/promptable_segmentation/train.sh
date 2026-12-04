export TRAIN_DATASETS=/PATH/TO/YOUR/DATASETS

run_name="gpu4-bs8-lr1e-4-iter50k-mosa"
ngpus=4
global_batch_size=8
CUDA_VISIBLE_DEVICES=0,1,2,3 python train_net.py \
    --num-gpus ${ngpus} \
    --resume \
    --config-file configs/semantic_sam_only_sa-1b_swinT.yaml \
        SOLVER.BASE_LR=1e-4 \
        SOLVER.IMS_PER_BATCH=${global_batch_size} \
        SOLVER.MAX_ITER=50000 \
        COCO.TEST.BATCH_SIZE_TOTAL=${ngpus} \
        SAM.TEST.BATCH_SIZE_TOTAL=${ngpus} \
        SAM.TRAIN.BATCH_SIZE_TOTAL=${global_batch_size} \
        SAM.TRAIN.BATCH_SIZE_PER_GPU=2 \
        TEST.EVAL_PERIOD=50000 \
        OUTPUT_DIR=data/output/${run_name}
