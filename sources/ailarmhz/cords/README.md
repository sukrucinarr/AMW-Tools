<div align="center">

# CoRDS

### Coreset-based Representative and Diverse Selection for Streaming Video Understanding

<p>
  <a href="#"><img alt="Venue" src="https://img.shields.io/badge/NeurIPS-2026-blue"></a>
  <a href="#"><img alt="Models" src="https://img.shields.io/badge/models-Qwen2--VL%20%7C%20Qwen2.5--VL-blue"></a>
  <a href="#"><img alt="Benchmarks" src="https://img.shields.io/badge/benchmarks-MLVU%20%7C%20Video--MME%20%7C%20EgoSchema%20%7C%20LongVideoBench-green"></a>
  <a href="#"><img alt="License" src="https://img.shields.io/badge/license-Apache%202.0-lightgrey"></a>
</p>

<p align="center">
  <img src="./images/teaser.png" width="820" alt="CoRDS teaser">
</p>

</div>

---

## Overview

**CoRDS** is a training-free KV-cache compression method for streaming video understanding with vision-language models. It selects a compact coreset of visual tokens that is simultaneously **representative** (covers the value-norm-weighted importance landscape) and **diverse** (orthogonal-bonus D&sup2; seeding spreads anchors across the residual subspace), enabling long-video inference under a tight memory budget while preserving downstream accuracy.

**Highlights**

- **Single, principled selector.** One coreset objective with an orthogonal-bonus term; no per-benchmark tuning.
- **Block-wise streaming.** Encoder and LLM are interleaved; KV is compressed between blocks, never materialising the full video cache.
- **Partial-layer compression.** Apply compression only to the bottom 25% of transformer layers (`--compression_layer_mode bottom25`), where redundancy is highest.
- **Plug-in to existing VLMs.** Works on Qwen2-VL / Qwen2.5-VL out of the box.

> ### Code release status
> This release contains the inference path, the CoRDS selector, and the cross-layer cascade (anchor/follower).

---

## Supported models in this release

| Backbone family | Tested checkpoints |
|---|---|
| Qwen2-VL    | `Qwen/Qwen2-VL-7B-Instruct` |
| Qwen2.5-VL  | `Qwen/Qwen2.5-VL-7B-Instruct` |

> Other backbones (LLaVA-NeXT-Video, LLaVA-Video-Qwen2, &hellip;) are **not** included in this release. The selector is model-agnostic, so extending CoRDS to those backbones is straightforward.

---

## Installation

```bash
pip install -r requirements.txt
```

Tested with `transformers==4.57.3`, `torch==2.6`, CUDA 12.4, `flash-attn==2.7.4`.

---

## Quick start: sample video

```bash
bash scripts/run_sample.sh 0   # GPU id
```

Runs Qwen2.5-VL-7B with CoRDS on the bundled sample video (`sample/video/`) and writes the result under `results/sample/`.

### Example output

**Setup.** ~220 s surveillance clip (~32K vision tokens) compressed to a ~4K budget with CoRDS.

**Question.** *Is there any abnormality in this surveillance video? If so, what type of abnormality is it?*

**Reference answer.** Robbery.

**CoRDS-4K (Qwen2.5-VL-7B).** The video shows two individuals entering a room and engaging in what appears to be a **robbery**; objects are taken and the scene is disturbed in a manner inconsistent with normal occupancy.

---

## Evaluation

```bash
# bash scripts/run_ovu.sh [GPU_ID] [MODEL_SIZE] [BLOCK_SIZE] [COMPRESS_FRAMES] [METHOD] [DATASET] [MAX_FRAMES] [DATA_PATH?]
bash scripts/run_ovu.sh 0 7 32 24 cords mlvu 768
```

### Supported benchmarks

| Benchmark   | Description |
|-------------|-------------|
| `mlvu`      | [MLVU](https://github.com/JUNJIE99/MLVU): Multi-task Long Video Understanding |
| `videomme`  | [Video-MME](https://video-mme.github.io/): Video Multi-Modal Evaluation |
| `lvb`       | [LongVideoBench](https://longvideobench.github.io/): long-context interleaved video-language QA |
| `egoschema` | [EgoSchema](https://egoschema.github.io/): egocentric video QA |

Download videos from each benchmark's official source. With `--load_dumped`, preprocessed pixel values are cached on the first run for faster re-evaluation.

### Slurm (optional)

```bash
OVU_DATASET=mlvu sbatch scripts/sbatch_ovu_mlvu.sh
OVU_DATASET=videomme sbatch scripts/sbatch_ovu_eval.sh
OVU_DATASET=egoschema sbatch scripts/sbatch_ovu_eval.sh
```

### Cross-layer cascade

Anchor layers run the full CoRDS selector; follower layers reuse the anchor's selected token indices on their own K/V. A policy is a JSON file:

```json
{
  "anchor_layers": [0, 2, 4],
  "follower_map": {"1": 0, "3": 2, "5": 4, "6": 4},
  "follower_mode": "hard_reuse",
  "active_layers": [0, 1, 2, 3, 4, 5, 6]
}
```

`follower_mode` is one of `hard_reuse`, `bicriteria_only`, `cheap_rerank`, `heuristic`, `full_cache`. Layers outside `active_layers` are not compressed. Pass the policy with `--cascade_policy_json`, e.g.

```bash
EXTRA_PY_ARGS="--cascade_policy_json policy.json" bash scripts/run_ovu.sh 0 7 32 24 cords egoschema 768
```

### Reproducing Table 1

Example: Qwen2.5-VL-3B on Video-MME (768 frames, bottom-25 layers, default hyperparameters). Set `VIDEOMME_DATA_PATH` to the benchmark root.

```bash
# |M| = 3K
OVU_MODEL_PATH=Qwen/Qwen2.5-VL-3B-Instruct bash scripts/run_ovu.sh 0 3 32 24 cords videomme 768
# |M| = 6K
OVU_MODEL_PATH=Qwen/Qwen2.5-VL-3B-Instruct bash scripts/run_ovu.sh 0 3 64 48 cords videomme 768
```

---

## Configuration

| Argument                    | Description |
|-----------------------------|-------------|
| `--compression_method`      | `cords` (this work), `uniform`, `swa`. |
| `--compression_layer_mode`  | Which transformer layers run the selector. Default: `bottom25` (paper setting); `all` runs it on every layer and is several times slower. |
| `--cascade_policy_json`     | Cross-layer cascade policy (JSON). Overrides `--compression_layer_mode`. |
| `--block_size`              | Number of frames processed per streaming block. Larger blocks &rarr; more parallelism, more peak memory. |
| `--compress_frame_num`      | Effective per-block frame budget after compression. With Qwen2-VL-7B at 768 frames, `block_size=32`, `compress_frame_num=24` corresponds to the 3K budget (\|M\|=3K). |
| `--max_frames_num`          | Maximum frames sampled from the input video. |
| `--load_dumped`             | Cache preprocessed pixel values; built from the raw videos on the first run and reused afterwards. |

### Headline configuration (CoRDS @ 3K KV budget, Qwen2-VL-7B)

```bash
--compression_method cords \
--compression_layer_mode bottom25 \
--block_size 32 \
--compress_frame_num 24 \
--max_frames_num 768
```

---

## Method (very brief)

CoRDS keeps a small set of vision-token KV pairs per streaming block by jointly optimising:

1. **Representativeness**: pooled value-norm importance, weighting tokens by their contribution to attention output.
2. **Diversity**: D&sup2; seeding in the joint (K,V) feature space, with an orthogonal-bonus term that penalises candidates whose residual is already covered by previously chosen anchors.
3. **Recency protection**: the last fraction of each block is force-included (`tar_ratio`), so the most recent context is never evicted.

Compression is applied only to the bottom 25% of language-model layers, where token-level redundancy is empirically highest; the remaining layers run at full KV length.

> Method details, ablations, and theoretical analysis are in the paper.

---

## Repository layout

```
.
├── inference.py        # Entry point: block-wise prefill + KV compression + generate
├── kvcache_utils.py    # CoRDS selector, baselines (uniform, swa), dispatch
├── cascade.py          # Anchor/follower cascade policy
├── dataset_utils.py    # Benchmark loaders, answer extraction
├── scripts/
│   ├── run_sample.sh       # Single-video demo
│   ├── run_ovu.sh          # Benchmark eval driver
│   ├── sbatch_ovu_mlvu.sh  # Slurm wrapper for MLVU
│   └── sbatch_ovu_eval.sh  # Slurm wrapper for VideoMME / EgoSchema
├── sample/             # Sample video + question JSON
└── images/             # Figures for this README
```

---

## Citation

```bibtex
@inproceedings{mahdizadeh2026cords,
  title     = {CoRDS: Coreset-based Representative and Diverse Selection for Streaming Video Understanding},
  author    = {Mahdizadeh, Ailar and Azadi, Puria and Li, Muchen and He, Xiangteng and Sigal, Leonid},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  year      = {2026}
}
```

---

## License

Apache License 2.0. See [LICENSE](./LICENSE).
