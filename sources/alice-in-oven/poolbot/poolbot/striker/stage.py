"""Striker stage: scene, environment and probe."""
import math
from pathlib import Path

import torch
import yaml

from ..robot import POLICY_JOINTS, group_gains
from ..stroke import kinematics as K
from ..stroke.geometry import TableGeom
from ..stroke.script import PHASES
from ..table import table_boxes
from . import task as T

ROOT = Path(__file__).resolve().parents[2]


def resolve(path):
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def load_start_states(path):
    return torch.load(resolve(path), map_location='cpu', weights_only=True)


def build(config, num_envs, device, seed, nominal, asset):
    from ..scene import actuator, make_env, set_cue_restitution
    from ..walker.policy import WalkerPolicy, load_actor
    from .env import CHAIN_POLICY, LEG_POLICY, StrikerEnv, prepare_pool
    chain = [POLICY_JOINTS[i] for i in CHAIN_POLICY]
    legs = [POLICY_JOINTS[i] for i in LEG_POLICY]
    cg = config['chain_gains']
    chain_gains = {j: (cg['stiffness'][i], cg['damping'][i], cg['effort'][i]) for i, j in enumerate(chain)}
    table, box_list = table_boxes(config['table'], config['table'].get('merged_cloth', False))
    ball = config['ball']
    env = make_env(num_envs=num_envs, env_spacing=config['run']['env_spacing_m'], device=device, seed=seed, nominal=nominal,
                   actuators=dict(chain=actuator(chain, chain_gains, cg['armature']),
                                  legs=actuator(legs, group_gains(legs, config['leg_gains']), .01)),
                   table=table, boxes=box_list, dr=config['dr'], dr_joints=legs,
                   balls=dict(radius=K.RADIUS, props=ball, colors={0: ball['color']}, objects=0),
                   bounce_threshold=config['physics']['bounce_threshold_mps'], asset=asset)
    set_cue_restitution(env, config['physics']['cue_restitution'])

    robot = env.scene['robot']
    walker_config = yaml.safe_load((ROOT / 'configs' / config['legs']['config']).read_text())
    actor = load_actor(resolve(config['legs']['checkpoint']), walker_config, device)
    q_nom = torch.tensor(nominal['q_nom'], device=device)
    ids = [robot.joint_names.index(j) for j in POLICY_JOINTS]
    walker = WalkerPolicy(walker_config, actor, q_nom, ids, CHAIN_POLICY, num_envs, device)
    chain_ids = [robot.joint_names.index(j) for j in chain]
    kp_walker = torch.tensor(cg['walker_stiffness'], device=device)
    kp_striker = torch.tensor(cg['stiffness'], device=device)
    pools, kinds = {}, None
    for name in ('train', 'probe'):
        b = load_start_states(config['start_states'][name])
        pools[name] = prepare_pool(b, walker, q_nom, chain_ids, kp_walker, kp_striker, device)
        kinds = list(b['station_kinds'])
    geom = TableGeom.from_table(table, box_list)
    env = StrikerEnv(env, config, walker, pools, nominal, geom, device, seed)
    env.station_kinds = kinds
    cc = config['candidates']
    env.build_candidates(torch.Generator().manual_seed(seed + 11), cc['per_row'], 'probe', int(cc['probe_level']), int(cc['chunk']))
    env.reset_all(desync=True)
    return env


def probe(env, runner, config, seed):
    """One deterministic top-level shot per env from the probe start states, repeated with seeds seed, seed + 1, ...
    until probe_min_shots are played."""
    run = config['run']
    rounds = max(1, math.ceil(int(run['probe_min_shots']) / env.num_envs)) if 'probe_min_shots' in run else 1
    policy = runner.get_inference_policy(device=env.device)
    records = []
    with torch.inference_mode():
        for k in range(rounds):
            env.set_probe(True, seed + k)
            obs, _ = env.get_observations()
            while not bool(env.probe_rec['done'].all()):
                obs, _, _, _ = env.step(policy(obs))
            records.append({key: v.clone() for key, v in env.probe_rec.items()})
        env.set_probe(False)
    rec = {k: sum(r[k] for r in records) if k == 'reasons' else torch.cat([r[k] for r in records]) for k in records[0]}
    speeds = run['probe_speed_bins']
    mask = rec['done']
    result = T.probe_summary(rec, mask, speeds)
    result['by_kind'] = {k: T.probe_summary(rec, mask & (rec['kind'] == i), speeds) for i, k in enumerate(env.station_kinds)}
    phases = lambda x: dict(zip(PHASES, torch.bincount(x[x >= 0], minlength=len(PHASES)).cpu().tolist()))
    result['fail_phase'] = phases(rec['fail_phase'])
    result['first_cue_touch_phase'] = phases(rec['touch_phase'])
    result['fail_reasons'] = dict(zip(T.FLAGS, rec['reasons'].cpu().tolist()))
    result['tip_err_at_contact_m'] = T.quant(rec['tip_err_contact'][mask], (.5, .9))
    return dict(seed=seed, rounds=rounds, score=result['within_1deg_05'] - result['fell'], eligible=True, **result)
