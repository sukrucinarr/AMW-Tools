# DemoHLM: From One Demonstration to Generalizable Humanoid Loco-Manipulation

Yuhui Fu, Feiyang Xie, Chaoyi Xu, Jing Xiong, Haoqi Yuan and Zongqing Lu. *IEEE Robotics and Automation Letters*, 2026. [Paper](https://doi.org/10.1109/LRA.2026.3666395) · [arXiv](https://arxiv.org/abs/2510.11258) · [Project website](https://beingbeyond.github.io/DemoHLM/)

DemoHLM generates randomized G1 trajectories from one reference per task. A frozen AMO controller walks to the object, then whole-body IK tracks the head and both hands. ACT, MLP and Diffusion Policy train on successful trajectories.

![DemoHLM method overview showing trajectory generation from a demonstration and policy learning](docs/images/overview.svg)

## Installation

Simulation uses Linux, an NVIDIA GPU and Isaac Gym Preview 4. Install the SDK bindings in a Python 3.8 environment with a compatible CUDA build of PyTorch. Run the following commands from the source directory containing `pyproject.toml`. For training alone, use `python -m pip install -e .` for ACT and MLP, or `python -m pip install -e '.[diffusion]'` for Diffusion Policy. [Isaac Gym](https://developer.nvidia.com/isaac-gym)

```sh
python -m pip install ninja -e '.[ik,diffusion]'
demohlm --help
```

The source includes the G1 models, AMO weights, box and cube geometry, and demonstrations for LiftBox, PressCube, OpenCabinet and PourWater. LiftBox and PressCube run with the included assets.

For the scenes below, set `DEMOHLM_SCENE_ASSETS` to your local scene directory. Keep each URDF's referenced meshes alongside it at their original relative paths.

| Task | Required paths under `DEMOHLM_SCENE_ASSETS` |
| --- | --- |
| OpenCabinet | `cabinet/mobility.urdf`, `cabinet_handle/handle.urdf` |
| PushCart | `cart/mobility.urdf` |
| EraseBoard | `cube/eraser.urdf`, `cube/whiteboard.urdf` |
| PourWater | `cube/bottle.urdf`, `cube/cup.urdf` |

The cabinet and cart geometry use PartNet-Mobility assets `1314c9a583812b9fc0eea8e38540939d` and `bf349aa23fd3b57387f1f5120cc1f`, respectively. Request access through the dataset provider. OpenCabinet also uses the separate movable handle listed above. [PartNet-Mobility](https://huggingface.co/datasets/sapien-sim/PartNetMobility)

```sh
export DEMOHLM_SCENE_ASSETS=/path/to/scene-assets
```

## Commands

| Command | Purpose |
| --- | --- |
| `demohlm generate` | Generate trajectories from a bundled task demonstration using simulator state and parallel whole-body IK. |
| `demohlm train` | Train an ACT, MLP or Diffusion Policy on generated trajectories. |
| `demohlm evaluate` | Run a trained policy in a task scene. The default object pose comes from simulator state. |

Use `--help` with any command to see its arguments. For head-camera RGB-D pose estimates during evaluation, use `--pose-source foundationpose++`. Set `DEMOHLM_FP_ROOT` to the FoundationPose++ checkout and `DEMOHLM_FP_PYTHON` to the Python interpreter with its native dependencies, scorer/refiner weights and Cutie weights installed. [FoundationPose++](https://github.com/teal024/FoundationPose-plus-plus)

## Inverse kinematics

Each worker owns a Pinocchio model and solves independent environments in double precision using Pink, Coal mesh distances and quadprog. Both robot variants use the G1 rubber-hand geometry for IK. The gripper simulator separately models its articulated fingers. The task reference selects one or four linearizations per 10 Hz tick. Four linearizations retain the original tick's displacement constraints. Use `--ik-workers` to set parallelism and `--ik-iterations` to override the reference setting. [IK parameters](demohlm/kinematics/parameters.py)

The IK extra selects Pinocchio 3.4.0 and Pink 3.1.0 for the Isaac Gym Python 3.8 environment. It selects Pinocchio 4.1.0 and Pink 4.4.0 on Python 3.10 and later. [Pinocchio](https://github.com/stack-of-tasks/pinocchio) · [Pink](https://github.com/pink-kinematics/pink)

## Policy observation

At each policy step, the simulator concatenates six quantities into a 71-dimensional observation.

o<sub>t</sub> = [q<sub>t</sub>, q̇<sub>t</sub>, φ<sub>t</sub>, θ<sub>t</sub>, p<sub>t</sub><sup>C</sup>, r<sub>t</sub><sup>C</sup>] ∈ ℝ<sup>71</sup> &emsp; (1)

The vectors q<sub>t</sub> and q̇<sub>t</sub> contain 31 joint positions and 31 joint velocities. The angles φ<sub>t</sub> and θ<sub>t</sub> give pelvis roll and pitch. The target position p<sub>t</sub><sup>C</sup> (XYZ, metres) and orientation r<sub>t</sub><sup>C</sup> (XYZW quaternion) are expressed in the head camera frame.

## Source layout

| Path under `demohlm/` | Contents |
| --- | --- |
| `demonstrations/` | Four final 10 Hz task references with wrist and head goals, contact ticks and gripper commands |
| `settings.py`, `robot.py` | Control rates, command ordering, joint names, URDF frames and actuator calibration |
| `kinematics/` | Robot model, constrained differential IK and process pool |
| `synthesis/` | Closed-loop trajectory generation |
| `sim/` | Scene distributions, controller, physics and task success criteria |
| `learning/` | Trajectory sampling, policies, training and evaluation |
| `perception/` | Head camera and FoundationPose++ interface |

## Citation

```bibtex
@article{demohlm,
  title={DemoHLM: From One Demonstration to Generalizable Humanoid Loco-Manipulation},
  author={Fu, Yuhui and Xie, Feiyang and Xu, Chaoyi and Xiong, Jing and Yuan, Haoqi and Lu, Zongqing},
  journal={IEEE Robotics and Automation Letters},
  year={2026},
  volume={11},
  number={4},
  pages={4393--4400},
  doi={10.1109/LRA.2026.3666395}
}
```

## License

The code is released under the MIT license. Robot assets and the AMO controller retain their upstream notices. [License](LICENSE) · [Unitree G1](https://github.com/unitreerobotics/unitree_ros/tree/master/robots/g1_description) · [AMO](https://github.com/OpenTeleVision/AMO)
