"""Striker actor for deployment: the deterministic policy of a training checkpoint."""
import torch
from torch import nn


def load_actor(path, config, device):
    """The actor of an rsl_rl ActorCritic checkpoint (ELU, no observation normalizer), sized from its weights."""
    saved = torch.load(str(path), map_location='cpu', weights_only=True)
    state = {k[len('actor.'):]: v for k, v in saved['model_state_dict'].items() if k.startswith('actor.')}
    hidden = [int(h) for h in config['ppo']['policy']['actor_hidden_dims']]
    dims = [int(state['0.weight'].shape[1]), *hidden, int(state['%d.weight' % (2 * len(hidden))].shape[0])]
    layers = []
    for i, (a, b) in enumerate(zip(dims[:-1], dims[1:])):
        layers.append(nn.Linear(a, b))
        if i < len(dims) - 2:
            layers.append(nn.ELU())
    actor = nn.Sequential(*layers)
    actor.load_state_dict(state, strict=True)
    return actor.to(device).eval().requires_grad_(False)
