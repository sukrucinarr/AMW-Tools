"""Train or evaluate one stage of the PoolBot policies.

usage: python scripts/train.py --config configs/walker_goal.yaml --out runs/walker_goal [--init CKPT] [--headless]
       python scripts/train.py --config configs/walker_nav_margin.yaml --out runs/eval --eval CKPT
"""
import argparse
import os
import sys
import traceback
from pathlib import Path

import yaml
from isaaclab.app import AppLauncher

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument('--config', type=Path, required=True)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--init', type=Path, default=None, help='checkpoint of the previous stage')
parser.add_argument('--seed', type=int, default=None)
parser.add_argument('--num-envs', type=int, default=None)
parser.add_argument('--max-iterations', type=int, default=None)
parser.add_argument('--eval', type=Path, default=None, help='evaluate this checkpoint instead of training')
parser.add_argument('--eval-seeds', type=int, nargs='+', default=[1901, 2901, 3901])
parser.add_argument('--asset', type=Path, default=None)
parser.add_argument('--legs', type=Path, default=None, help='striker: walker checkpoint that holds the legs')
parser.add_argument('--start-states', type=Path, nargs=2, default=None, metavar=('TRAIN', 'PROBE'),
                    help='striker: start-state files for training and for the probe')
AppLauncher.add_app_launcher_args(parser)
args = parser.parse_args()
config = yaml.safe_load(args.config.read_text())
if args.legs is not None:
    config['legs']['checkpoint'] = str(args.legs.resolve())
if args.start_states is not None:
    config['start_states'] = dict(train=str(args.start_states[0].resolve()), probe=str(args.start_states[1].resolve()))
args.out.mkdir(parents=True, exist_ok=True)
app = AppLauncher(args).app

status = 1
try:
    import torch

    from poolbot import training
    from poolbot.robot import ASSET, load_nominal

    run = config['run']
    seed = run['seed'] if args.seed is None else args.seed
    num_envs = args.num_envs or run['num_envs']
    device = args.device
    torch.manual_seed(seed)
    nominal = load_nominal()
    if config['kind'] == 'walker':
        from poolbot.walker.stage import build, probe
    else:
        from poolbot.striker.stage import build, probe
    env = build(config, num_envs=num_envs, device=device, seed=seed, nominal=nominal, asset=args.asset or ASSET)
    runner = training.make_runner(env, config['ppo'], args.out / 'rsl_rl', device)
    if config['ppo'].get('zero_actor_output'):
        training.zero_actor_output(runner)
    if args.eval is not None:
        runner.load(str(args.eval))
        results = {s: probe(env, runner, config, s) for s in args.eval_seeds}
        training.save_json(args.out / 'eval.json', dict(checkpoint=str(args.eval), seeds=results))
    else:
        if args.init is not None:
            training.load_init(runner, args.init, device, config.get('init', {}).get('critic_pad', 0))
        elif 'init' in config:
            raise ValueError('stage %s starts from %s: pass --init' % (args.config.stem, config['init']['stage']))
        training.train(runner, run, config['ppo'], args.out, lambda i: probe(env, runner, config, run['probe_seed']),
                       args.max_iterations or run['max_iterations'], getattr(env, 'before_chunk', None))
    status = 0
except Exception:
    traceback.print_exc()
finally:
    # SimulationApp.close() can hang on headless cluster nodes; every output is written by now
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(status)
