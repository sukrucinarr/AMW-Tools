"""PPO training loop shared by the walker and striker stages (rsl_rl OnPolicyRunner, trained in chunks)."""
import copy
import json
import math
import os
import time
from pathlib import Path

import torch


class MemoryWriter:
    """Stands in for rsl_rl's SummaryWriter and keeps a chunk's scalars in memory."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.sums, self.counts = {}, {}

    def add_scalar(self, tag, value, step=None):
        self.sums[tag] = self.sums.get(tag, 0.) + float(value)
        self.counts[tag] = self.counts.get(tag, 0) + 1

    def means(self):
        return {k: self.sums[k] / self.counts[k] for k in self.sums}

    def __getattr__(self, name):
        return lambda *a, **k: None


def clean(x):
    """JSON-safe copy: tensors and arrays to numbers and lists, NaN and inf to None."""
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean(v) for v in x]
    if hasattr(x, 'tolist'):
        x = x.tolist()
        if isinstance(x, list):
            return clean(x)
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def save_json(path, value):
    tmp = Path(str(path) + '.tmp')
    tmp.write_text(json.dumps(clean(value), indent=2) + '\n')
    os.replace(tmp, path)


def make_runner(env, ppo, log_dir, device):
    from rsl_rl.runners import OnPolicyRunner
    train_cfg = dict(num_steps_per_env=ppo['num_steps_per_env'], save_interval=10 ** 9, empirical_normalization=False,
                     logger='tensorboard', policy=copy.deepcopy(ppo['policy']), algorithm=copy.deepcopy(ppo['algorithm']))
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    runner = OnPolicyRunner(env, train_cfg, log_dir=str(log_dir), device=device)
    # learn() only creates a writer when none exists
    runner.writer, runner.logger_type = MemoryWriter(), 'tensorboard'
    return runner


def load_init(runner, path, device, critic_pad=0):
    """Initialise the policy from a checkpoint (fresh optimizer). critic_pad appends zero critic input columns for
    observations the checkpoint's stage did not have."""
    state = dict(torch.load(path, map_location=device, weights_only=False)['model_state_dict'])
    if critic_pad:
        w = state['critic.0.weight']
        state['critic.0.weight'] = torch.cat((w, w.new_zeros(w.shape[0], critic_pad)), 1)
    runner.alg.policy.load_state_dict(state, strict=True)


def zero_actor_output(runner):
    """Zero the actor's last layer, so a residual policy starts as the scripted base alone."""
    last = runner.alg.policy.actor[-1]
    with torch.no_grad():
        last.weight.zero_()
        last.bias.zero_()


def set_actor_frozen(policy, frozen):
    """Freeze or release the actor and the action std; the critic keeps training."""
    for name, param in policy.named_parameters():
        if not name.startswith('critic.'):
            param.requires_grad_(not frozen)


def train(runner, run, ppo, out, probe, max_iterations, before_chunk=None):
    """Train in chunks of run['chunk'] iterations. Every chunk writes checkpoints/latest.pt and a progress.jsonl row;
    every probe_interval the probe runs and checkpoints/best.pt keeps the highest probe score. With critic_warmup_iterations the actor
    and std stay frozen at a fixed critic_warmup_lr first. probe(iteration) returns a dict with score and eligible."""
    out = Path(out)
    native = out / 'checkpoints'
    native.mkdir(parents=True, exist_ok=True)
    alg, writer, algo = runner.alg, runner.writer, ppo['algorithm']
    chunk, warmup = run['chunk'], run.get('critic_warmup_iterations', 0)
    if warmup % chunk:
        raise ValueError('the critic warmup must end on a chunk boundary')

    def checkpoint(name):
        tmp = native / (name + '.tmp')
        runner.save(str(tmp))
        os.replace(tmp, native / name)

    def set_phase(warming):
        set_actor_frozen(alg.policy, warming)
        alg.schedule = 'fixed' if warming else algo['schedule']
        alg.learning_rate = run['critic_warmup_lr'] if warming else algo['learning_rate']
        for group in alg.optimizer.param_groups:
            group['lr'] = alg.learning_rate

    start = time.time()
    best = dict(score=-math.inf, iteration=None)
    result = probe(0)
    save_json(out / 'probe_00000.json', result)
    iteration, phase = 0, None
    while iteration < max_iterations:
        warming = iteration < warmup
        if warming != phase:
            set_phase(warming)
            phase = warming
        if before_chunk is not None:
            before_chunk(iteration)
        writer.reset()
        t0 = time.time()
        runner.learn(num_learning_iterations=chunk)
        iteration += chunk
        for f in Path(runner.log_dir).glob('model_*.pt'):
            f.unlink()
        scalars = writer.means()
        row = dict(iteration=iteration, elapsed_s=time.time() - start, chunk_s=time.time() - t0, critic_warmup=warming,
                   learning_rate=float(alg.learning_rate), action_std=float(alg.policy.action_std.mean()),
                   mean_reward=scalars.get('Train/mean_reward'), mean_episode_length=scalars.get('Train/mean_episode_length'),
                   value_loss=scalars.get('Loss/value_function'), surrogate_loss=scalars.get('Loss/surrogate'),
                   episode={k: v for k, v in scalars.items() if k.startswith('Episode/')})
        with (out / 'progress.jsonl').open('a') as f:
            f.write(json.dumps(clean(row)) + '\n')
        checkpoint('latest.pt')
        if iteration % 500 == 0:
            checkpoint('model_%05d.pt' % iteration)
        if iteration % run['probe_interval'] == 0:
            result = probe(iteration)
            save_json(out / ('probe_%05d.json' % iteration), result)
            if result['eligible'] and result['score'] > best['score']:
                checkpoint('best.pt')
                best = dict(score=result['score'], iteration=iteration)
                save_json(out / 'best.json', best)
    checkpoint('final.pt')
    save_json(out / 'completed.json', dict(iterations=iteration, best=best, elapsed_s=time.time() - start))
    return best
