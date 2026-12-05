"""Closed-loop policy rollouts. Count each environment once at its first success."""

import statistics

import torch

from ..settings import FALL_HEIGHT_M
from ..sim.metrics import success


@torch.inference_mode()
def evaluate(env, policy, trials, seeds, horizon, execute):
    records = []
    for seed in seeds:
        torch.manual_seed(seed)
        scene_rng = torch.Generator(device=env.device).manual_seed(seed)
        count = 0
        for start in range(0, trials, env.count):
            n = min(env.count, trials - start)
            obs = env.reset(generator=scene_rng)
            done = torch.zeros(n, device=env.device, dtype=torch.bool)
            ok = torch.zeros_like(done)
            for step in range(horizon):
                if step % execute == 0:
                    chunk = policy(obs)
                obs = env.step(chunk[:, step % execute])
                ok |= success(env)[:n] & ~done
                done |= ok | (env.actor("robot")[:n, 2] < FALL_HEIGHT_M)
                if done.all():
                    break
            count += ok.sum().item()
        records.append(dict(seed=seed, successes=count, trials=trials, percent=100 * count / trials))
        print(f"{env.name}  seed {seed}  {count}/{trials}", flush=True)
    rates = [r["percent"] for r in records]
    return dict(
        task=env.name,
        method=policy.config["method"],
        horizon=horizon,
        execute=execute,
        seeds=records,
        mean_percent=statistics.mean(rates),
        population_sd=statistics.pstdev(rates),
    )
