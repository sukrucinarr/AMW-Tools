EVAL_DIR=$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/generation_metrics/$LVAE_TIMESTAMP
NUM_SAMPLES=1000

python $PRITTI_DEVKIT_ROOT/pritti/metrics/generation/evaluator.py \
    $EVAL_DIR/ref_batch_fps_$NUM_SAMPLES.npz \
    $EVAL_DIR/samples_batch_fps_$NUM_SAMPLES.npz \
    --mode fps
