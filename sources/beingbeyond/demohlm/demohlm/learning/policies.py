"""State-conditioned policies that predict a 20-step chunk of high-level commands."""

import math

import torch
from torch import nn
from torch.nn import functional as F

from .parameters import (
    ACT_DECODER_LAYERS,
    ACT_ENCODER_LAYERS,
    ACT_FEEDFORWARD,
    ACT_HEADS,
    ACT_KL_WEIGHT,
    ACT_LATENT,
    ACT_WIDTH,
    MLP_WIDTHS,
    POSE_SIZE,
    SINUSOID_BASE,
)


def masked_mean(error, valid):
    return ((error.mean(-1) * valid).sum(1) / valid.sum(1)).mean()


class ChunkMLP(nn.Module):
    def __init__(self, obs_dim, action_dim, chunk):
        super().__init__()
        self.chunk = chunk
        widths = (obs_dim, *MLP_WIDTHS)
        layers = []
        for src, dst in zip(widths, widths[1:]):
            layers.extend((nn.Linear(src, dst), nn.ReLU()))
        self.network = nn.Sequential(*layers, nn.Linear(widths[-1], action_dim * chunk))

    def forward(self, obs):
        return self.network(obs).reshape(len(obs), self.chunk, -1)

    def loss(self, obs, actions, valid):
        return masked_mean((self(obs) - actions).square(), valid)


class EncoderBlock(nn.TransformerEncoderLayer):
    def forward(self, x, pos, padding=None):
        query = x + pos
        attended = self.self_attn(query, query, x, key_padding_mask=padding, need_weights=False)[0]
        x = self.norm1(x + self.dropout1(attended))
        return self.norm2(x + self.dropout2(self.linear2(self.dropout(self.activation(self.linear1(x))))))


class DecoderBlock(nn.TransformerDecoderLayer):
    def forward(self, x, query, memory, pos):
        attended = self.self_attn(x + query, x + query, x, need_weights=False)[0]
        x = self.norm1(x + self.dropout1(attended))
        attended = self.multihead_attn(x + query, memory + pos, memory, need_weights=False)[0]
        x = self.norm2(x + self.dropout2(attended))
        return self.norm3(x + self.dropout3(self.linear2(self.dropout(self.activation(self.linear1(x))))))


class ACT(nn.Module):
    def __init__(self, obs_dim, action_dim, chunk):
        super().__init__()
        width = ACT_WIDTH

        def encoder():
            return nn.ModuleList(
                EncoderBlock(width, ACT_HEADS, ACT_FEEDFORWARD, batch_first=True)
                for _ in range(ACT_ENCODER_LAYERS)
            )

        self.posterior = encoder()
        self.encoder = encoder()
        self.decoder = nn.ModuleList(
            DecoderBlock(width, ACT_HEADS, ACT_FEEDFORWARD, batch_first=True)
            for _ in range(ACT_DECODER_LAYERS)
        )
        self.readout = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, action_dim))
        self.cls = nn.Parameter(torch.randn(1, 1, width))
        self.proprio = nn.Linear(obs_dim - POSE_SIZE, width)
        self.posterior_proprio = nn.Linear(obs_dim - POSE_SIZE, width)
        self.object = nn.Linear(POSE_SIZE, width)
        self.action = nn.Linear(action_dim, width)
        self.distribution = nn.Linear(width, 2 * ACT_LATENT)
        self.latent = nn.Linear(ACT_LATENT, width)
        self.positions = nn.Parameter(torch.randn(1, 3, width))
        self.queries = nn.Parameter(torch.randn(1, chunk, width))
        phase = torch.arange(chunk + 2)[:, None] * torch.exp(
            -math.log(SINUSOID_BASE) * torch.arange(0, width, 2) / width
        )
        self.register_buffer("time", torch.stack((phase.sin(), phase.cos()), -1).flatten(1))

    def forward(self, obs, z=None):
        if z is None:
            z = obs.new_zeros(len(obs), ACT_LATENT)
        memory = torch.stack(
            (self.latent(z), self.proprio(obs[:, :-POSE_SIZE]), self.object(obs[:, -POSE_SIZE:])), 1
        )
        for layer in self.encoder:
            memory = layer(memory, self.positions)
        x = torch.zeros_like(self.queries).expand(len(obs), -1, -1)
        for layer in self.decoder:
            x = layer(x, self.queries, memory, self.positions)
        return self.readout(x)

    def loss(self, obs, actions, valid):
        tokens = torch.cat(
            (
                self.cls.expand(len(obs), -1, -1),
                self.posterior_proprio(obs[:, :-POSE_SIZE])[:, None],
                self.action(actions),
            ),
            1,
        )
        padding = F.pad(~valid, (2, 0), value=False)
        for layer in self.posterior:
            tokens = layer(tokens, self.time, padding)
        mu, logvar = self.distribution(tokens[:, 0]).chunk(2, -1)
        z = mu + (0.5 * logvar).exp() * torch.randn_like(mu)
        kl = -0.5 * (1 + logvar - mu.square() - logvar.exp()).sum(-1).mean()
        return masked_mean((self(obs, z) - actions).abs(), valid) + ACT_KL_WEIGHT * kl


def make_policy(method, obs_dim, action_dim, chunk):
    if method == "diffusion":
        from .diffusion import DiffusionPolicy

        return DiffusionPolicy(obs_dim, action_dim, chunk)
    return {"act": ACT, "mlp": ChunkMLP}[method](obs_dim, action_dim, chunk)
