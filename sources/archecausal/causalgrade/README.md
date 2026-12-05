<p align="center">
  <a href="https://arxiv.org/abs/2610.40692"><img src="https://img.shields.io/badge/arXiv-2610.40692-b31b1b" alt="arXiv 2610.40692"></a>
  <a href="https://github.com/kongming611/CausalGrade"><img src="https://img.shields.io/badge/GitHub-CausalGrade-181717?logo=github" alt="GitHub repository"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue" alt="Apache 2.0 license"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11 or later"></a>
  <a href="https://huggingface.co/DMIRLAB/CDFM"><img src="https://img.shields.io/badge/CDFM%20weights-Hugging%20Face-ffbd45" alt="CDFM weights on Hugging Face"></a>
</p>

# CausalGrade: Evidence-Guided Causal Graph Scoring with Jev

CausalGrade ranks candidate causal graphs for a shared set of observed variables. It combines statistical diagnostics with CDFM edge probabilities and asks Jev to judge each directed edge. The resulting judgment matrix `Q` is computed once and reused across all candidates. A graph earns credit for both included and omitted edges according to `Q`.

<p align="center">
  <img src="assets/evidence_pipeline.png" width="100%" alt="CausalGrade workflow. Statistical evidence and CDFM probabilities inform Jev's edge judgments. The same judgment matrix scores every candidate adjacency matrix.">
</p>

## Benchmark results

| Dataset | Instances | CDFM | Self-Compatibility (κG) | CausalGrade |
| --- | ---: | ---: | ---: | ---: |
| Synthetic | 800 | 22.38% | 25.79% | **31.06%** |
| Light | 400 | 6.50% | 5.88% | **60.25%** |
| Sachs | 200 | 0.00% | 37.75% | **58.75%** |
| Tennessee Eastman | 200 | 0.00% | 88.25% | **96.75%** |

Each instance has a shared pool of five candidates, one each from PC, GES, DirectLiNGAM, NOTEARS, and CDFM. A hit means selecting a candidate with the minimum SHD2 in that pool. SHD2 counts a reversed edge twice. When candidates tie for first, the hit rate uses uniform selection among them. Light, Sachs, and Tennessee Eastman instances are repeated subsamples within each system.

## Installation

Clone the repository and install from its root with Python 3.11 or later.

```sh
python -m pip install .
```

To compute `Q` from observations, install a CUDA-enabled build of PyTorch before installing the inference dependencies. [PyTorch installation guide](https://pytorch.org/get-started/locally/)

```sh
python -m pip install ".[inference]"
```

## Quick start

### Score candidate graphs offline

Use your existing `Q` matrix and candidate adjacency matrices. `candidates` has shape `(M, D, D)` and contains binary DAGs with a zero diagonal. In each adjacency matrix and in `Q`, `[i, j]` denotes the edge from variable `i` to variable `j` in the data's column order. The returned `(M,)` array follows the candidate order, with higher scores indicating better agreement with `Q`.

```python
import numpy as np
from causalgrade import score_candidates

Q = np.array([[0.0, 0.9, 0.2], [0.1, 0.0, 0.8], [0.1, 0.2, 0.0]])
candidates = np.array([
    [[0, 1, 0], [0, 0, 1], [0, 0, 0]],
    [[0, 0, 1], [0, 0, 0], [0, 0, 0]],
])
scores = score_candidates(candidates, Q)
print(scores)  # [5.1 3.1]
```

### Compute `Q` from observations

Download the CDFM configuration and weights. CausalGrade verifies both files before loading the checkpoint. [CDFM checkpoint](https://huggingface.co/DMIRLAB/CDFM)

```sh
hf download DMIRLAB/CDFM config.json model.safetensors --local-dir ./cdfm-checkpoint
```

Set `TYPESAFE_API_KEY` in your environment for the `jev-1.13.0` API call. Save your own observations and candidate adjacency matrices as NumPy arrays. The observations must have at least five rows and three finite, nonconstant numeric columns.

```python
import numpy as np
from causalgrade import judge_edges, score_candidates

data = np.load("observations.npy", allow_pickle=False)
candidates = np.load("candidates.npy", allow_pickle=False)
Q = judge_edges(data, checkpoint="cdfm-checkpoint")
scores = score_candidates(candidates, Q)
print(np.argsort(-scores, kind="stable"))  # candidate indices, highest score first
```

## Links

- [CausalGrade preprint (arXiv v1)](https://arxiv.org/abs/2610.40692v1)
- [Upstream CDFM checkpoint (Hugging Face)](https://huggingface.co/DMIRLAB/CDFM)
- [CausalGrade GitHub repository](https://github.com/kongming611/CausalGrade)

## License

CausalGrade is licensed under the [Apache License 2.0](LICENSE).

## Citation

If you use CausalGrade in your research, please cite the current manuscript.

```bibtex
@unpublished{zhong2026causalgrade,
  title   = {{CausalGrade}: Evidence-Guided Causal Graph Scoring with Jev},
  author  = {Jiangming Zhong and Qiaoxi Cai and Wanyi Chen and Jiale Li and
            Borui Li and Jiawei Zhu and Guanting Wu},
  journal = {arXiv preprint arXiv:2610.40692},
  year    = {2026},
}
```
