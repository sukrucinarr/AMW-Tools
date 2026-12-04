#!/bin/bash
#SBATCH --job-name=cords-mlvu
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=2
#SBATCH --mem=128G
#SBATCH --time=6:00:00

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
DATASET="${OVU_DATASET:-mlvu}"
MAX_FRAMES="${OVU_MAX_FRAMES:-768}"
DATA_PATH="${OVU_DATA_PATH:-}"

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
# Set this to your MLVU benchmark root before launching.
export MLVU_DATA_PATH="${MLVU_DATA_PATH:-/path/to/MLVU}"

bash "${ROOT_DIR}/scripts/run_ovu.sh" \
  "${GPU_ID}" \
  "${MODEL_B}" \
  "${BLOCK_SIZE}" \
  "${COMPRESS_FRAMES}" \
  "${METHOD}" \
  "${DATASET}" \
  "${MAX_FRAMES}" \
  "${DATA_PATH}"
