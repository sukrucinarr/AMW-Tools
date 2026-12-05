#!/bin/bash
# Co-evolution training loop — "general" (non-math) prompt variant.
# Runs the domain-general regime from R-Zero's "remove math prompt" ablation.
#
# Diffs vs main.sh:
#   - QUESTIONER_JINJA=questioner_general.jinja  (uses new questioner_general_format prompt)
#   - QGEN_PROMPT=general                        (question_generate.py + _freeform.py use domain-general prompt)
#   - RM_THRESHOLD relaxed (RM was tuned on math; general Qs may score lower)
#
# Usage: bash scripts/main_general.sh <Base_Model> <Model_Abbr> <GPU_TRAIN> <GPU_INFERENCE>
# Example:
#   bash scripts/main_general.sh Qwen/Qwen3-8B-Base qwen3_8b_nomath_baseline 0 1
#   VOCAB_METHOD=vocab_dropout VOCAB_RATIO=0.75 \
#       bash scripts/main_general.sh Qwen/Qwen3-8B-Base qwen3_8b_nomath_vdrop75 2 3

set -e

# --- Storage / cache: keep everything inside the R-Zero project tree --
# Redirect storage via STORAGE_PATH if the default volume is constrained.
# all writes (models, HF cache, wandb, ray, datasets) into the project.
SCRIPT_DIR_GEN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR_GEN}/.." && pwd)"
export STORAGE_PATH="${STORAGE_PATH:-${PROJECT_ROOT}/rzero_artifacts}"

# --- Activate the R-Zero venv so flask/vllm/verl are importable -------
# (Scripts use bare `python3` from PATH which lacks flask. Prepending the
# venv's bin to PATH makes `python` and `python3` resolve to it.)
if [ -d "${PROJECT_ROOT}/.venv" ]; then
    export PATH="${PROJECT_ROOT}/.venv/bin:${PATH}"
    export VIRTUAL_ENV="${PROJECT_ROOT}/.venv"
    # Make `python3` resolve into the venv too (venv only ships `python`).
    if [ ! -e "${PROJECT_ROOT}/.venv/bin/python3" ]; then
        ln -sf "${PROJECT_ROOT}/.venv/bin/python" "${PROJECT_ROOT}/.venv/bin/python3" || true
    fi
fi

# --- vLLM caches: disable compile cache (prevents stale-artifact corruption
# across iterations) and redirect any remaining vLLM cache writes into the
# project tree so nothing lands in $HOME/.cache.
export VLLM_DISABLE_COMPILE_CACHE=1
mkdir -p "${STORAGE_PATH}/vllm_cache"
export VLLM_CACHE_ROOT="${STORAGE_PATH}/vllm_cache"
export XDG_CACHE_HOME="${STORAGE_PATH}/xdg_cache"
mkdir -p "${XDG_CACHE_HOME}"

# --- Prompt variant toggles -------------------------------------------
export QUESTIONER_JINJA="${QUESTIONER_JINJA:-questioner_general.jinja}"
export QGEN_PROMPT="${QGEN_PROMPT:-general}"

# Skywork RM was tuned on math reasoning; relax the threshold so non-math
# questions don't get over-filtered. Override by exporting RM_THRESHOLD.
# (Note: if Skywork RM not installed, freeform.py auto-skips RM scoring.)
export RM_THRESHOLD="${RM_THRESHOLD:-2.0}"

echo "========================================"
echo "R-Zero GENERAL (non-math) prompt mode"
echo "========================================"
echo "  STORAGE_PATH     = $STORAGE_PATH"
echo "  QUESTIONER_JINJA = $QUESTIONER_JINJA"
echo "  QGEN_PROMPT      = $QGEN_PROMPT"
echo "  RM_THRESHOLD     = $RM_THRESHOLD"
echo "========================================"

# Disk-saving mode: skip per-iter HF pushes (slow) but DO delete prior-iter
# checkpoints locally as we go. Final v_TOTAL_ITERATIONS push happens after.
export AUTO_PUSH_HF="${AUTO_PUSH_HF:-0}"
export LOCAL_CLEANUP_INTERMEDIATE="${LOCAL_CLEANUP_INTERMEDIATE:-1}"
export KEEP_ITER_1="${KEEP_ITER_1:-0}"   # don't reserve iter1 — disk is tight

# Run the main R-Zero loop (5 iterations by default)
set +e
bash "${SCRIPT_DIR_GEN}/main.sh" "$@"
MAIN_EC=$?
set -e

# ---- Final HF push (only the last iter) ----
Model_abbr_arg="$2"
TOTAL_ITERS="${TOTAL_ITERATIONS:-5}"

if [ "$MAIN_EC" -eq 0 ] && [ -n "${HUGGINGFACENAME:-}" ] && [ -n "${HF_TOKEN:-}" ]; then
    for kind in questioner solver; do
        for step in 20 15 10 5; do
            CKPT="${STORAGE_PATH}/models/${Model_abbr_arg}_${kind}_v${TOTAL_ITERS}/global_step_${step}/actor/huggingface"
            if [ -d "$CKPT" ]; then
                REPO_ID="${HUGGINGFACENAME}/${Model_abbr_arg}_${kind}_v${TOTAL_ITERS}"
                echo "Final push: ${CKPT} -> ${REPO_ID}"
                python "${SCRIPT_DIR_GEN}/push_and_verify.py" "$CKPT" "$REPO_ID" || \
                    echo "Final push failed for ${REPO_ID} — leaving local copy intact." >&2
                break
            fi
        done
    done
else
    echo "Skipping final HF push (MAIN_EC=$MAIN_EC, HUGGINGFACENAME=${HUGGINGFACENAME:-unset})."
fi

exit $MAIN_EC
