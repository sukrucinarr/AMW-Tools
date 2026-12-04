#!/bin/bash
# Slurm driver for benchmarks (videomme, egoschema). Set OVU_DATASET, optionally OVU_DATA_PATH.
#SBATCH --job-name=cords-eval
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=2
#SBATCH --mem=128G
#SBATCH --time=6:00:00
#SBATCH --qos=high

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
if [ ! -f "${ROOT_DIR}/scripts/run_ovu.sh" ] && [ -n "${SLURM_SUBMIT_DIR:-}" ]; then
  ROOT_DIR="${SLURM_SUBMIT_DIR}"
fi
cd "${ROOT_DIR}"

GPU_ID="${OVU_GPU_ID:-0}"
MODEL_B="${OVU_MODEL_B:-7}"
BLOCK_SIZE="${OVU_BLOCK:-32}"
COMPRESS_FRAMES="${OVU_COMPRESS_FRAMES:-24}"
METHOD="${OVU_METHOD:-cords}"
DATASET="${OVU_DATASET:?Set OVU_DATASET (e.g. videomme or egoschema)}"
MAX_FRAMES="${OVU_MAX_FRAMES:-768}"
DATA_PATH="${OVU_DATA_PATH:-}"

DEFAULT_VM="/datasets/Video-LLM-Eval/Video-MME"
DEFAULT_EGO="/datasets/Video-LLM-Eval/Egoschema"

case "${DATASET}" in
  videomme)
    export VIDEOMME_DATA_PATH="${DATA_PATH:-${VIDEOMME_DATA_PATH:-$DEFAULT_VM}}"
    # Expect mp4 (or .avi/.mov/.mkv) under $VIDEOMME_DATA_PATH/data/, video/, videos/, or flat in the root.
    # If decord cannot open files, qwen-vl-utils falls back to torchvision; see egoschema case for workarounds.
    ;;
  egoschema)
    export EGOSCHEMA_DATA_PATH="${DATA_PATH:-${EGOSCHEMA_DATA_PATH:-$DEFAULT_EGO}}"
    # EgoSchema needs real files under $EGOSCHEMA_DATA_PATH/video/ or .../videos/ (<q_uid>.mp4, etc.).
    # If decord cannot open a file, qwen-vl-utils falls back to torchvision.io.read_video; some torchvision
    # wheels omit video I/O. Then either fix the path so decord succeeds, upgrade torchvision+PyAV, or e.g.:
    #   export FORCE_QWENVL_VIDEO_READER=torchcodec
    # (requires torchcodec in the env).
    ;;
  *)
    echo "sbatch_ovu_eval.sh: unsupported OVU_DATASET=${DATASET} (expected videomme or egoschema)" >&2
    exit 1
    ;;
esac

EXTRA_ARGS="${EXTRA_PY_ARGS:-}"
if [ -n "${OVU_MAX_EVAL_SAMPLES:-}" ]; then
  EXTRA_ARGS="${EXTRA_ARGS} --max_eval_samples ${OVU_MAX_EVAL_SAMPLES}"
fi
EXTRA_ARGS="$(echo "$EXTRA_ARGS" | xargs)"
export EXTRA_PY_ARGS="$EXTRA_ARGS"

echo "Running: method=${METHOD}, model=${MODEL_B}B, block=${BLOCK_SIZE}, compress=${COMPRESS_FRAMES}, dataset=${DATASET}"
if [ -n "$EXTRA_ARGS" ]; then
  echo "Extra args: ${EXTRA_ARGS}"
fi

# Point PYTHON at your conda/venv interpreter, e.g.:
#   export PYTHON=/path/to/envs/cords/bin/python
export PYTHON="${PYTHON:-python3}"

bash "${ROOT_DIR}/scripts/run_ovu.sh" \
  "${GPU_ID}" \
  "${MODEL_B}" \
  "${BLOCK_SIZE}" \
  "${COMPRESS_FRAMES}" \
  "${METHOD}" \
  "${DATASET}" \
  "${MAX_FRAMES}" \
  ""
