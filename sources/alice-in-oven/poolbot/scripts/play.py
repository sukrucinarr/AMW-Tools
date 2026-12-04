"""Play full games of pool with the trained walker and striker, one game per env.

usage: python scripts/play.py --out runs/games [--games 128] [--first-game 512] [--headless]

Game g places its balls and the robot's start from the config seed and g, so runs with different --first-game play
different games. Writes result.json (summary), shots.json (every decision) and trajectory.npz (the record envs).
"""
import argparse
import os
import sys
import time
import traceback
from pathlib import Path

import yaml
from isaaclab.app import AppLauncher

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

parser = argparse.ArgumentParser()
parser.add_argument('--config', type=Path, default=ROOT / 'configs' / 'game.yaml')
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--games', type=int, default=None, help='number of games, one per env')
parser.add_argument('--first-game', type=int, default=0)
parser.add_argument('--max-game-s', type=float, default=None)
parser.add_argument('--striker', type=Path, default=None, help='striker checkpoint')
parser.add_argument('--walker', type=Path, default=None, help='walker checkpoint')
parser.add_argument('--legs', type=Path, default=None, help="walker checkpoint that holds the striker's legs")
parser.add_argument('--asset', type=Path, default=None)
AppLauncher.add_app_launcher_args(parser)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
app = AppLauncher(args).app

status = 1
try:
    import numpy as np
    import torch

    from poolbot import navigation
    from poolbot.game import world
    from poolbot.game.env import MODES, Game
    from poolbot.game.planner import Planner
    from poolbot.robot import ASSET, POLICY_JOINTS, group_gains, load_nominal
    from poolbot.scene import actuator, make_env, set_cue_restitution
    from poolbot.striker.env import CHAIN_POLICY, LEG_POLICY, StrikerEnv
    from poolbot.striker.policy import load_actor as load_striker
    from poolbot.striker.stage import resolve
    from poolbot.stroke import kinematics as K
    from poolbot.stroke.geometry import TableGeom
    from poolbot.table import table_boxes
    from poolbot.training import save_json
    from poolbot.walker.policy import WalkerPolicy, load_actor as load_walker

    read = lambda name: yaml.safe_load((ROOT / 'configs' / name).read_text())
    game = yaml.safe_load(args.config.read_text())
    if args.max_game_s is not None:
        game['max_game_s'] = args.max_game_s
    striker_cfg = read(game['striker']['config'])
    striker_cfg['elevation'].update(game['striker']['elevation'])
    legs_cfg, walker_cfg = read(striker_cfg['legs']['config']), read(game['walker']['config'])
    n = args.games or game['num_games']
    seed, device = int(game['seed']), args.device
    torch.manual_seed(seed)
    nominal = load_nominal()

    # scene: the striker's table and actuators, the cue ball and 8 object balls
    chain = [POLICY_JOINTS[i] for i in CHAIN_POLICY]
    legs = [POLICY_JOINTS[i] for i in LEG_POLICY]
    cg = striker_cfg['chain_gains']
    chain_gains = {j: (cg['stiffness'][i], cg['damping'][i], cg['effort'][i]) for i, j in enumerate(chain)}
    table, box_list = table_boxes(striker_cfg['table'], striker_cfg['table'].get('merged_cloth', False))
    ball = striker_cfg['ball']
    env = make_env(num_envs=n, env_spacing=striker_cfg['run']['env_spacing_m'], device=device, seed=seed, nominal=nominal,
                   actuators=dict(chain=actuator(chain, chain_gains, cg['armature']),
                                  legs=actuator(legs, group_gains(legs, striker_cfg['leg_gains']), .01)),
                   table=table, boxes=box_list, dr=striker_cfg['dr'], dr_joints=legs,
                   balls=dict(radius=K.RADIUS, props=ball, colors={0: ball['color'], **game['balls']['colors']}, objects=8),
                   bounce_threshold=striker_cfg['physics']['bounce_threshold_mps'], asset=args.asset or ASSET)
    set_cue_restitution(env, striker_cfg['physics']['cue_restitution'])

    # policies: the striker's legs, the walker and the striker actor
    robot = env.scene['robot']
    q_nom = torch.tensor(nominal['q_nom'], device=device)
    ids = [robot.joint_names.index(j) for j in POLICY_JOINTS]
    legs_actor = load_walker(args.legs or resolve(striker_cfg['legs']['checkpoint']), legs_cfg, device)
    striker_legs = WalkerPolicy(legs_cfg, legs_actor, q_nom, ids, CHAIN_POLICY, n, device)
    walker_actor = load_walker(args.walker or resolve(game['walker']['checkpoint']), walker_cfg, device)
    walker = WalkerPolicy(walker_cfg, walker_actor, q_nom, ids, [], n, device)
    actor = load_striker(args.striker or resolve(game['striker']['checkpoint']), striker_cfg, device)
    geom = TableGeom.from_table(table, box_list)
    striker = StrikerEnv(env, striker_cfg, striker_legs, {}, nominal, geom, device, seed)

    # planner, ball layouts and robot starts
    planner = Planner(dict(walker_cfg['nav'], table=walker_cfg['table']), game['planner']['params'])
    nav = planner.nav
    carrot = navigation.Carrot(n, int(nav['k_max']), float(nav['ds_m']), float(nav['lookahead_m']), int(nav['window']), device)
    first = args.first_game
    layouts = world.game_layouts(planner, n, seed, first)
    starts = np.stack([navigation.sample_start(np.random.default_rng([seed, g, int(game['start_stream'])]), planner.table,
                                               np.zeros(3), 'ring', nav) for g in range(first, first + n)])

    play = Game(env, striker, walker, actor, planner, game['planner']['decide'], game, layouts, starts, seed, device)
    play.start(carrot)
    print('playing %d games from game %d' % (n, first), flush=True)
    t0, every, done = time.time(), int(game['progress_every_steps']), False
    while not done:
        done = play.step()
        if play.step_count % every == 0 or done:
            modes = torch.bincount(play.mode, minlength=len(MODES)).cpu().tolist()
            ended = int((play.end >= 0).sum())
            print('step %d sim %.0f s  %s  ended %d/%d  %.1f steps/s' % (
                play.step_count, play.step_count * play.dt, dict(zip(MODES, modes)), ended, n,
                play.step_count / (time.time() - t0)), flush=True)
    summary = play.summary()
    save_json(args.out / 'result.json', dict(games=n, first_game=first, max_game_s=game['max_game_s'], summary=summary))
    save_json(args.out / 'shots.json', play.records())
    traj = play.trajectory()
    if traj:
        np.savez_compressed(args.out / 'trajectory.npz', **traj)
    print('cleared %d/%d (%.3f)' % (summary['cleared'], n, summary['clear_rate']), flush=True)
    status = 0
except Exception:
    traceback.print_exc()
finally:
    # SimulationApp.close() can hang on headless cluster nodes; every output is written by now
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(status)
