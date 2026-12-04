"""Record the striker's start states: the walker walks every env to its station and the final states are saved.

usage: python scripts/build_start_states.py --checkpoint checkpoints/walker_nav.pt --seed 2901 --out start_states_train.pt
       python scripts/build_start_states.py --checkpoint checkpoints/walker_nav.pt --seed 3901 --out start_states_eval.pt

Each env runs one deterministic walker episode (the probe of walker_nav) without the timeout reset, so every env ends
the episode where it stands. The striker trains only on the states marked arrived.
"""
import argparse
import os
import sys
import tempfile
import traceback
from pathlib import Path

import yaml
from isaaclab.app import AppLauncher

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument('--config', type=Path, default=ROOT / 'configs' / 'walker_nav.yaml')
parser.add_argument('--checkpoint', type=Path, required=True)
parser.add_argument('--seed', type=int, required=True)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--num-envs', type=int, default=4096)
parser.add_argument('--asset', type=Path, default=None)
AppLauncher.add_app_launcher_args(parser)
args = parser.parse_args()
config = yaml.safe_load(args.config.read_text())
args.out.parent.mkdir(parents=True, exist_ok=True)
app = AppLauncher(args).app

status = 1
try:
    import torch

    from poolbot import navigation, training
    from poolbot.robot import ASSET, load_nominal
    from poolbot.walker.stage import build

    device = args.device
    torch.manual_seed(config['run']['seed'])
    env = build(config, num_envs=args.num_envs, device=device, seed=config['run']['seed'], nominal=load_nominal(),
                asset=args.asset or ASSET)
    runner = training.make_runner(env, config['ppo'], tempfile.mkdtemp(), device)
    runner.load(str(args.checkpoint))
    policy = runner.get_inference_policy(device=device)
    with torch.inference_mode():
        env.set_probe(True, args.seed)
        station, station_kind = env.station.clone(), env.station_kind.clone()
        steps, env.T = env.T, 10 ** 9
        obs, _ = env.get_observations()
        for _ in range(steps):
            obs, _, _, _ = env.step(policy(obs))
        env.T = steps
        d, n = env.robot.data, env.num_envs
        states = dict(seed=args.seed, joint_names=list(env.robot.joint_names), station_kinds=list(navigation.CATEGORIES),
                      arrived=env.recorder.arrived, root_pos=d.root_pos_w - env.origin, root_quat=d.root_quat_w,
                      joint_pos=d.joint_pos, station=station, station_kind=station_kind,
                      walker_obs=env.history.reshape(n, -1), walker_action=env.action, walker_age=env.episode_length_buf)
        summary = env.recorder.summary()
    torch.save({k: v.clone().cpu() if torch.is_tensor(v) else v for k, v in states.items()}, args.out)
    print('%s: %d/%d arrived, score %.4f' % (args.out, int(states['arrived'].sum()), n, summary['score']), flush=True)
    status = 0
except Exception:
    traceback.print_exc()
finally:
    # SimulationApp.close() can hang on headless cluster nodes; every output is written by now
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(status)
