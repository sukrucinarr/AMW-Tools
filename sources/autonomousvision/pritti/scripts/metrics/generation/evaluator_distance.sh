EVAL_DIR=$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/generation_metrics/$LVAE_TIMESTAMP
DISTANCE_THRESHOLD=10

python $PRITTI_DEVKIT_ROOT/pritti/metrics/generation/evaluator.py \
    $EVAL_DIR/ref_batch_distance_${DISTANCE_THRESHOLD}m.npz \
    $EVAL_DIR/samples_batch_distance_${DISTANCE_THRESHOLD}m.npz \
    --mode distance
