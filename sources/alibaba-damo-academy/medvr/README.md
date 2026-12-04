<div align="center">
  <img src="docs/logo.png" alt="logo" height="150">
  <h1 style="font-size: 32px; font-weight: bold;"> MedVR: Annotation-Free Medical Visual Reasoning via Agentic Reinforcement Learning </h1>
  <a href="https://openreview.net/pdf?id=cK35kNVm5r">
    <img src="https://img.shields.io/badge/📑 Paper-MedVR-brown" alt="Paper">
  </a>
  <a href="https://github.com/alibaba-damo-academy/MedVR">
    <img src="https://img.shields.io/badge/🤗 huggingface-Model-purple" alt="checkpoint">
  </a>
  <a href="https://github.com/alibaba-damo-academy/MedVR">
    <img src="https://img.shields.io/badge/ Github-Homepage-black?logo=github" alt="Code">
  </a>
  <a href="./LICENSE">
    <img src="https://img.shields.io/badge/📃 License-Apache%202.0-blue.svg" alt="License">
  </a>
</div>

## 🔥 News
+ **[2026.03.23]** 🎉 We have released the training code for MedVR.
+ **[2026.01.26]** 🎉 MedVR has been accepted by ICLR 2026 as Poster presentation.

## 📖 Overview
Medical Vision-Language Models (VLMs) hold immense promise for complex clinical tasks, but their reasoning capabilities are often constrained by text-only paradigms that fail to ground inferences in visual evidence. **MedVR** addresses this limitation by empowering medical VLMs to perform complex reasoning through naturally interleaving textual deliberation with image manipulation tools.

![](docs/introduction.png)

**Key Features:**
- We introduce MedVR, the first end-to-end reinforcement learning framework that integrates visual and textual reasoning for medical VLMs, eliminating the need for costly intermediate supervision.
- We propose two novel, label-free mechanisms: Entropy-guided Visual Regrounding (EVR) for uncertainty-aware exploration and Consensus-based Credit Assignment (CCA) for self-generated supervision, which collectively create a self-supervising curriculum for fine-grained visual reasoning.
- We establish new state-of-the-art results on multiple public medical VQA benchmarks, showcasing MedVR's broad applicability, robustness, and enhanced reasoning capabilities in the medical domain.

![](docs/framework.png)

## 📊 Main Results
MedVR establishes a new state-of-the-art (SOTA) across a comprehensive suite of medical VQA benchmarks, outperforming both general-purpose and domain-specific vision-language models. 

![](docs/results.png)

## 🎨 Case Study
We present representative case studies. These examples showcase a dynamic, multi-step diagnostic workflow that mimics the iterative analysis of human clinical experts.

![](docs/case_study.png)

## 🛠️ Installation

```bash
# Clone the repository
git clone https://github.com/alibaba-damo-academy/MedVR.git
cd MedVR

# Install dependencies
pip install -r requirements.txt
```

## 🚀 Quick Start
You can preprocess your dataset by following [DATA PROCESS](scripts/data_preprocess.py). After that, update the corresponding dataset paths in the configuration, and run the script below to start training. We recommend using no less than 16 GPUs (2 nodes x 8 GPUs) for 7B training.
```bash
bash scripts/train_medvr.sh
```
For evaluation, we build upon [MedEvalKit](https://github.com/alibaba-damo-academy/MedEvalKit) and extend it with support for tool use, which enables our evaluation pipeline. The corresponding evaluation code will be released in a future update.

## 📂 Programming Guide 

<details>
<summary>General Introduction for Codes</summary>

### General Introduction

The code in this repository is a medical agentic RL training framework based on [DeepEyes](https://github.com/Visual-Agent/DeepEyes). 

The code is designed to fulfill the following needs:
- **High efficient Agent RL training**: Agent rollout is asynchronous among all data parallel groups.
- **Allowing dynamic multi-modal input in agent observations**: This is the key for the RL training of "thinking with images" ability.
- **Allowing hybrid training for agent data with different tools and non-agentic data**: Tool usage is not hard-coded in rollout loop, instead, each sample can specify its own tool usage constraint via `env_name` field.
- **Support for algorithm**: PPO, GRPO, and reinforce++ are supported. We modified the advantage estimation, the policy loss masks, as well as the mrope for Qwen-VL models, to make it compatible with the interleaved structure of agentic multi-turn RL training.
- **Annotation-free visual reasoning**: MedVR enables training without human annotations for intermediate reasoning steps, thanks to two core mechanisms: **Entropy-guided Visual Regrounding (EVR)** and **Consensus-based Credit Assignment (CCA)**. For implementation details:
  - EVR: see `verl/workers/agent/entropy_loop.py`
  - CCA: see `verl/workers/reward_manager/consensus.py`
</details>

<details>
<summary>Training on Customized Datasets</summary>

### Use your own data
Add an additional field `env_name` to your data parquet files. The `env_name` of each sample should specify the which tool is allowed to use when performing agent rollout. For non-agent training data, leave the `env_name` to None or empty string.

The rest part is no different to the original VeRL dataset format. Refer to [VeRL official documentation](https://verl.readthedocs.io/en/latest/index.html) for details.

</details>

<details>
<summary>Training with Customized Tools</summary>

### Implement your own tools
Implement your tool function in a new class that inherents `ToolBase` class in [verl/workers/agent/tool_envs.py](verl/workers/agent/tool_envs.py) as its base class.

The subclass MUST include `name` variable, whose value corresponds to the `env_name` field in training data parquet files.

Implement the `execute` and `reset` functions. Here is an simple example:

Example code:
```python
class CustomTool(ToolBase):
    name = "custom_tool_v0"

    def __init__(self, _name, _desc, _params, **kwargs):
        super().__init__(name=self.name)

    def execute(self, action_string: str, **kwargs) -> tuple:
        """
        Execute the tool functionality based on the LLM generated text.
        This function is called EACH TIME after vllm.generate
        
        Args:
            action_string: The string generated by LLM via vllm.generate.

        Returns:
            observation: The structured observation with the processed image.
            reward: setting a non-zero value if you want to assign a reward to the LAST GENERATED TOKEN in the intermediate steps.
            done: Whether the episode is terminated.
            info: Additional info.
        """
        pass

    def reset(self, raw_prompt, multi_modal_data, origin_multi_modal_data, **kwargs):
        """
        This function is called ONLY ONCE when initializing the tools

        Args:
            raw_prompt: setting config param `data.return_raw_chat=True` to get raw prompt input.
            multi_modal_data: refer to vllm documentation for details https://docs.vllm.ai/en/stable/features/multimodal_inputs.html
            origin_multi_modal_data: VLM vision processor can modify the original images, typically by resizing, when they are too small or too large, use this param if you want to get access to the unmodified vision input.
        """
        pass
```

Refer to [verl/workers/agent/envs/mm_process_engine/visual_toolbox_v2.py](verl/workers/agent/envs/mm_process_engine/visual_toolbox_v2.py) as an example for the `image_zoom_in_tool` in DeepEyes.

**Important**: Import your custom tool in [verl/workers/agent/__init__.py](verl/workers/agent/__init__.py)

```python
from .envs.your_custom_tool import CustomTool
```

</details>

## 📚 Citation

If you find this work useful, please consider citing:

```bibtex
@inproceedings{jiangmedvr,
  title={MedVR: Annotation-Free Medical Visual Reasoning via Agentic Reinforcement Learning},
  author={Jiang, Zheng and Guo, Heng and Fang, Chengyu and Xiao, Changchen and Hu, Xinyang and Sun, Lifeng and Xu, Minfeng},
  booktitle={The Fourteenth International Conference on Learning Representations}
}
```

## 📄 License

This project is released under [Apache licence](./LICENSE).

## 🙏 Acknowledgments

We would like to thank the following repos for their great work:
- This work is built upon the [DeepEyes](https://github.com/Visual-Agent/DeepEyes) and [MedEvalKit](https://github.com/alibaba-damo-academy/MedEvalKit).
- This work utilizes models from [Qwen](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct).

