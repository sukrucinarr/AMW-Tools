#!/usr/bin/env bash
set -euo pipefail

# Install 3D-RFT and the local Qwen-VL utilities.
pip install -e ./src/r1-v
pip install -e "./src/qwen-vl-utils[decord]"

# Runtime dependencies not declared by the base package.
pip install wandb==0.18.3 tensorboardx torchvision nltk rouge_score vllm==0.7.2
pip install flash-attn==2.5.5 --no-build-isolation

# Install the compatible Transformers source package separately (see README.md).
# pip install git+https://github.com/huggingface/transformers.git@336dc69d63d56f232a183a3e7f52790429b871ef
