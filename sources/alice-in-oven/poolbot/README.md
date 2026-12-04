# PoolBot: A Humanoid Robot for Playing Complete Racks of Pool

Code implementation for the paper

> **PoolBot: A Humanoid Robot for Playing Complete Racks of Pool**
>
> Haotian Meng, [Ting Huang](https://github.com/Believeht029), [Mingju Gao](https://gasaiyu.github.io/), and [Hao Tang](https://ha0tang.github.io/)<sup>†</sup>
>
> School of Computer Science, Peking University
>
> <sup>†</sup>Corresponding author.
>
> #### [Paper](https://arxiv.org/abs/2612.01696) | [Website](https://alice-in-oven.github.io/PoolBot/) | [Models](https://huggingface.co/whatever2003/PoolBot) 

https://github.com/user-attachments/assets/6c52dd34-585e-4815-890b-ebb999b1b7e8

## ✏️ Citation

If you use PoolBot in your research, please cite the paper.

```bibtex
@article{meng2026poolbot,
  title={{PoolBot}: A Humanoid Robot for Playing Complete Racks of Pool},
  author={Meng, Haotian and Huang, Ting and Gao, Mingju and Tang, Hao},
  journal = {arXiv preprint arXiv:2612.01696},
  year    = {2026}
}
```

---

## 🏃 Introduction

PoolBot plays complete games of pool with a simulated Unitree G1 and a cue mounted on its right forearm. For each shot, the planner chooses both a cue-ball launch and a stance from which the robot can execute it. The robot walks to that stance, checks the shot from its actual position, and strikes. The robot cleared all eight object balls in **405 of 512 held-out layouts (79.1%)**.

![PoolBot system overview. The planner selects a stance and cue-ball launch, the walking policy reaches the stance, and the striking policy plays the shot. Once the balls stop, the simulator supplies the state for the next decision.](assets/poolbot-overview.png)

- **(a) Execution-aware shot planner.** From the ball positions and robot pose, the planner considers pots and legal safety shots. It checks whether the robot can reach a stance and swing the cue clear of the rails and other balls. Monte Carlo rollouts with errors in launch direction and speed score the feasible candidates. The planner returns a base pose and a cue-ball launch command.
- **(b) Walking policy.** The goal-conditioned policy takes the robot around the table to the selected stance. Once the robot is within 2 cm and 2° of the target and nearly still for one second, the system checks the shot again from the actual pelvis pose. If the stroke is infeasible, the planner chooses again.
- **(c) Striking policy.** A scripted stroke uses inverse kinematics to aim the cue and a minimum-jerk motion to drive it through contact. A learned residual adjusts the waist and arm targets to match the commanded launch. A frozen leg policy with a small learned correction keeps the robot balanced.
- **(d) Simulated scene.** Isaac Lab runs the walking and striking policies at 50 Hz while PhysX advances at 200 Hz. Robot and ball states carry over between shots. When the balls stop, the planner reads their new positions directly from the simulator.

## 🗂️ Repository Structure

| Path | Contents |
|---|---|
| [poolbot/walker/](poolbot/walker) | Walking environment, rewards and the arrival probe |
| [poolbot/striker/](poolbot/striker) | Striking environment, shot curriculum and rewards |
| [poolbot/stroke/](poolbot/stroke) | Cue kinematics, inverse kinematics and the scripted stroke |
| [poolbot/game/](poolbot/game) | Shot planner, layout generator and the full-game driver |
| [configs/](configs) | One configuration per training stage, plus [game.yaml](configs/game.yaml) for full games |
| [scripts/](scripts) | Training, start-state recording and game evaluation |

## 📦 Data Preparation

PoolBot generates games in Isaac Lab from a seeded layout generator. Each game starts with a cue ball and eight object balls scattered across the table, and the robot starts at a random pose around it. The robot can pot the balls in any order. [Layout generator](poolbot/game/world.py) · [Game configuration](configs/game.yaml)

1. **Development layouts (0–511).** These layouts were used to develop the planner. The cue ball and object balls are sampled with at least 5 mm of clearance from one another, the cushions, and the pockets.
2. **Held-out layouts (512–1023).** The evaluation script takes the index of the first layout in a batch. Indices 512, 640, 768, and 896 cover the full held-out set in four batches of 128.

The striking policy trains on states recorded at the end of walking episodes. Each state holds the robot pose, joint positions and walker history at an arrival next to the table. [Start-state recorder](scripts/build_start_states.py)

## ⚙️ Environment Setup

The full evaluation uses Linux, one NVIDIA GPU, Python 3.10, Isaac Sim 4.5.0, and Isaac Lab 2.1.1 (evaluated at commit `90b79bb`). Install Isaac Sim and Isaac Lab first, activate that Python environment, and run the following from the repository root. The remaining package versions are pinned in [requirements.txt](requirements.txt).

```bash
python -m pip install torch==2.7.0 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements.txt
```

On first launch, Isaac Sim prompts for acceptance of the NVIDIA Omniverse EULA. For an unattended run, you can record acceptance by setting `OMNI_KIT_ACCEPT_EULA=Y`.

### Pretrained Checkpoints

Download the files below from [Hugging Face](https://huggingface.co/whatever2003/PoolBot) into `checkpoints/`. The configurations read them from there.

| File | Role |
|---|---|
| `walker_nav_margin.pt` | Walking policy used in full games |
| `walker_nav.pt` | Walking policy that holds the legs during the stroke |
| `striker.pt` | Striking residual |
| `start_states_train.pt` | Recorded walker arrivals for striker training |
| `start_states_eval.pt` | Recorded walker arrivals for the striker probe |

The robot asset [g1_29dof_forearm_cue.usd](assets/g1_29dof_forearm_cue.usd) is the Unitree G1 with the cue fixed to its right forearm.

## 🚀 Training

Both policies are trained with proximal policy optimization (PPO) in 4,096 parallel environments. Every stage runs through [train.py](scripts/train.py) with its configuration. A stage writes `checkpoints/best.pt` under its output directory, and the next stage starts from that file. The released checkpoints are the `best.pt` of their stages.

| Stage | Configuration | Iterations | Hours on one RTX 4090 |
|---|---|---:|---:|
| Goal-conditioned walking | [walker_goal.yaml](configs/walker_goal.yaml) | 3,000 | 3.9 |
| Walking around the table | [walker_nav.yaml](configs/walker_nav.yaml) | 2,500 | 3.6 |
| Walking with cue clearance | [walker_nav_margin.yaml](configs/walker_nav_margin.yaml) | 2,000 | 3.0 |
| Striking residual | [striker_base.yaml](configs/striker_base.yaml) | 3,000 | 6.0 |
| Refined stroke | [striker.yaml](configs/striker.yaml) | 3,000 | 5.6 |

### Stage 1: Goal-Conditioned Walking

The walking policy first learns to stop at a target position and heading. The second stage adds routes around the table to stances on all four sides. The third stage penalizes the cue for coming within 2 cm of the table and tightens the final heading. [Walking environment](poolbot/walker/env.py) · [Walking rewards](poolbot/walker/task.py)

```bash
python scripts/train.py --config configs/walker_goal.yaml --out runs/walker_goal --headless
python scripts/train.py --config configs/walker_nav.yaml --out runs/walker_nav \
  --init runs/walker_goal/checkpoints/best.pt --headless
python scripts/train.py --config configs/walker_nav_margin.yaml --out runs/walker_nav_margin \
  --init runs/walker_nav/checkpoints/best.pt --headless
```

The striker's start states come from the second-stage walker. Each run walks 4,096 robots to their stances and records where they stop.

```bash
python scripts/build_start_states.py --checkpoint runs/walker_nav/checkpoints/best.pt --seed 2901 \
  --out runs/start_states/train.pt --headless
python scripts/build_start_states.py --checkpoint runs/walker_nav/checkpoints/best.pt --seed 3901 \
  --out runs/start_states/eval.pt --headless
```

### Stage 2: Learning the Striking Residual

Each training episode starts from a recorded walker arrival and a shot that passes the kinematic check at that pose. The actor initially adds zero correction to the scripted stroke. As the policy learns to match the commanded launch, the curriculum widens the shot range to ±10° in azimuth and 0.2–0.8 m/s in speed. [Stroke script](poolbot/stroke/script.py) · [Striking environment](poolbot/striker/env.py)

```bash
python scripts/train.py --config configs/striker_base.yaml --out runs/striker_base \
  --legs runs/walker_nav/checkpoints/best.pt \
  --start-states runs/start_states/train.pt runs/start_states/eval.pt --headless
```

### Stage 3: Refining the Stroke

The second phase of striker training starts from the best first-phase checkpoint. An additional reward penalizes sideways cue-tip motion at contact. Both striker phases run for 3,000 PPO iterations.

```bash
python scripts/train.py --config configs/striker.yaml --out runs/striker \
  --init runs/striker_base/checkpoints/best.pt --legs runs/walker_nav/checkpoints/best.pt \
  --start-states runs/start_states/train.pt runs/start_states/eval.pt --headless
```

## 📊 Evaluation

A game counts as cleared when the robot pockets all eight object balls. A scratch ends the game if the cue ball is pocketed or leaves the table. The held-out evaluation used four batches of 128 layouts. [Per-batch results](results/heldout_games_512_1023.json)

| Layouts | Cleared | Scratch | Stuck | Fell |
|---|---:|---:|---:|---:|
| 512–639 | 101 / 128 | 25 | 1 | 1 |
| 640–767 | 99 / 128 | 24 | 4 | 1 |
| 768–895 | 105 / 128 | 23 | 0 | 0 |
| 896–1023 | 100 / 128 | 27 | 0 | 1 |
| **Total** | **405 / 512** | **99** | **5** | **3** |

The paper also evaluates the striker on 4,096 held-out single-shot start states with commanded speeds of 0.2–0.8 m/s. For the released striker, the median absolute launch errors on valid hits were **0.10° in direction** and **5.2 mm/s in speed** (Table 1, averaged over three evaluations).

### Reproducing the Paper

To reproduce the full-game result in Table 4, place the checkpoints in `checkpoints/` and run the four held-out batches. Each run plays 128 games in parallel on one GPU.

```bash
for first in 512 640 768 896; do
  python scripts/play.py --first-game $first --out outputs/games_$first --headless || break
done
```

Each batch takes about two hours on one RTX 4090. Individual game outcomes can vary across GPU models. To evaluate your own policies, pass `--striker`, `--walker` and `--legs` with the checkpoints from training.

To evaluate a walker or striker checkpoint on its own probe, run `train.py` with `--eval`. It writes `eval.json` with the probe results for each seed.

```bash
python scripts/train.py --config configs/striker.yaml --out runs/striker_eval --eval checkpoints/striker.pt --headless
```

| Output | Contents |
|---|---|
| `result.json` | Per-game outcomes, shot counts and the clear rate of the batch |
| `shots.json` | Every planner decision and stroke |
| `trajectory.npz` | Robot and ball poses of the first eight games, for rendering |

## 😘 Acknowledgement

We thank the Isaac Sim, Isaac Lab, and RSL-RL teams for the simulation and reinforcement learning tools, and Unitree Robotics for the G1 model used to build the forearm-mounted cue asset.
