SEED=0
JOB_NAME=preprocessing
NUM_SAMPLES=1000

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=fps_reference_sampling \
reference_sampling.num_samples=$NUM_SAMPLES \
seed=$SEED \
job_name=$JOB_NAME