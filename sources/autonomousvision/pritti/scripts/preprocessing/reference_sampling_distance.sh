SEED=0
JOB_NAME=preprocessing
DISTANCE_THRESHOLD=10

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=distance_reference_sampling \
reference_sampling.distance_threshold=$DISTANCE_THRESHOLD \
seed=$SEED \
job_name=$JOB_NAME