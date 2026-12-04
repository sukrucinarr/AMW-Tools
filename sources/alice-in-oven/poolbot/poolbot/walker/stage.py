"""Walker stage: scene, environment and probe."""
import torch

from ..robot import POLICY_JOINTS, WALKER_JOINTS, group_gains
from ..table import table_boxes


def build(config, num_envs, device, seed, nominal, asset):
    from ..scene import actuator, make_env
    from .env import WalkerEnv
    driven = [POLICY_JOINTS[i] for i in WALKER_JOINTS]
    table, box_list = table_boxes(config['table'])
    env = make_env(num_envs=num_envs, env_spacing=config['run']['env_spacing_m'], device=device, seed=seed, nominal=nominal,
                   actuators=dict(walker=actuator(driven, group_gains(driven, config['gains']), .01)), table=table,
                   boxes=box_list, dr=config['dr'], dr_joints=driven, asset=asset)
    return WalkerEnv(env, config, nominal, device, seed)


def probe(env, runner, config, seed):
    """One deterministic episode per env from the probe seed's start states."""
    policy = runner.get_inference_policy(device=env.device)
    with torch.inference_mode():
        env.set_probe(True, seed)
        obs, _ = env.get_observations()
        for _ in range(env.T):
            obs, _, _, _ = env.step(policy(obs))
        result = env.recorder.summary()
        env.set_probe(False)
    return dict(seed=seed, **result)
