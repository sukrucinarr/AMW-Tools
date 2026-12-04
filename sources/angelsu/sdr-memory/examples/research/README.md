# Research Experiments

These scripts are the original research experiments that led to sdr-memory.
They require the `research` optional dependencies:

```bash
pip install sdr-memory[research]
```

## Experiments

### experiment_01.py — ADEM-Lite (Hopfield Retrieval) vs TF-IDF

Compares modern Hopfield network associative retrieval against a TF-IDF
cosine-similarity baseline. Uses TF-IDF vectors projected to a latent space
via SVD, then applies Hopfield energy-based sharpening.

**Finding:** Hopfield sharpening provided modest improvements over raw TF-IDF
on the cue-target retrieval task.

### experiment_02.py — ADEM-Contrastive (Dual Encoder + InfoNCE)

Trains a dual-encoder MLP with InfoNCE contrastive loss to learn separate
query and key embeddings. Evaluates retrieval quality against the TF-IDF
baseline.

**Finding:** Learned embeddings outperformed TF-IDF, especially on
semantically similar but lexically different cue-target pairs.

### experiment_02_semantic.py — Semantic Encoder + Hopfield

Uses a pre-trained sentence transformer (MiniLM) as the backbone instead of
TF-IDF features. Applies Hopfield-style softmax sharpening over semantic
embeddings.

**Finding:** Semantic embeddings + Hopfield achieved the best absolute
retrieval metrics but required a GPU-capable transformer model.

### experiment_02_hybrid.py — Hybrid Lexical + Semantic Retrieval

Fuses TF-IDF and semantic similarity scores with a tunable alpha weight.
Alpha is optimized on a validation split, then evaluated on a held-out test
set.

**Finding:** The hybrid approach captured both lexical overlap and semantic
similarity, often outperforming either method alone.

### experiment_05_reconstruction.py — Reconstruction from Compressed Bottleneck

Tests whether semantic attributes (entity, status, cause, action, urgency) can
be reconstructed from a 32-dimensional bottleneck representation. Includes a
corruption test to measure robustness to noisy/partial cues.

**Finding:** Multi-head classifiers recovered attributes well above chance from
the compressed representation, supporting the thesis that memories can be
meaningfully reconstructed from compact encodings.

## Data Format

All experiments expect JSONL files with `cue` and `target` fields. See
`data/README.md` for details.

## Running

Each experiment accepts `--help` for full argument documentation:

```bash
python examples/research/experiment_01.py --samples-path data/samples_test.jsonl --results-path results/out.json
```
