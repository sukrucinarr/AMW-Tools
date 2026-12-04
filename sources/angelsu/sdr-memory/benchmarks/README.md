# Benchmarks

## vector_duel.py

Compares dense 32-dimensional vectors (PCA-compressed sentence embeddings +
cosine similarity) against sparse 4096-bit SDR vectors (random projection +
k-Winner-Take-All + Hamming distance) for memory retrieval.

### Requirements

```bash
pip install sdr-memory[research]
```

### Running

```bash
python benchmarks/vector_duel.py \
    --data-path data/fact_pairs_all.jsonl \
    --out-path benchmarks/results/duel_results.json \
    --memory-size 1600 \
    --num-queries 100
```

### Pre-computed Results

See `results/duel_results.json` for results from the original research run.

Key finding: Sparse 4096-bit SDR vectors achieved **92% top-1** accuracy vs
**81% top-1** for dense 32D vectors on noisy query retrieval, at the cost of
~2x slower search time (still sub-3ms per query).
