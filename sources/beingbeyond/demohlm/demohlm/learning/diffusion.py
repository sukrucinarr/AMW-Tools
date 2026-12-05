"""FiLM-conditioned temporal U-Net and the 100-step DDPM action sampler."""

import math

import torch
from diffusers import DDPMScheduler
from torch import nn
from torch.nn import functional as F

from .parameters import (
    DIFFUSION_CHANNELS,
    DIFFUSION_GROUPS,
    DIFFUSION_KERNEL,
    DIFFUSION_STEPS,
    DIFFUSION_TIME_DIM,
    SINUSOID_BASE,
)
from .policies import masked_mean


def conv(src, dst):
    return nn.Sequential(
        nn.Conv1d(src, dst, DIFFUSION_KERNEL, padding=DIFFUSION_KERNEL // 2),
        nn.GroupNorm(DIFFUSION_GROUPS, dst),
        nn.Mish(),
    )


class Residual(nn.Module):
    def __init__(self, src, dst, condition):
        super().__init__()
        self.first = conv(src, dst)
        self.second = conv(dst, dst)
        self.modulation = nn.Sequential(nn.Mish(), nn.Linear(condition, 2 * dst))
        self.skip = nn.Conv1d(src, dst, 1) if src != dst else nn.Identity()

    def forward(self, x, context):
        scale, bias = self.modulation(context)[:, :, None].chunk(2, 1)
        return self.skip(x) + self.second(scale * self.first(x) + bias)


class NoisePredictor(nn.Module):
    def __init__(self, obs_dim, action_dim):
        super().__init__()
        half_time = DIFFUSION_TIME_DIM // 2
        self.register_buffer(
            "frequencies", torch.exp(torch.arange(half_time) * (-math.log(SINUSOID_BASE) / (half_time - 1)))
        )
        first, middle, last = DIFFUSION_CHANNELS
        self.time = nn.Sequential(
            nn.Linear(DIFFUSION_TIME_DIM, last), nn.Mish(), nn.Linear(last, DIFFUSION_TIME_DIM)
        )
        condition = obs_dim + DIFFUSION_TIME_DIM
        self.down = nn.ModuleList()
        for src, dst in ((action_dim, first), (first, middle), (middle, last)):
            sample = nn.Conv1d(dst, dst, 3, 2, 1) if dst != last else nn.Identity()
            self.down.append(
                nn.ModuleList([Residual(src, dst, condition), Residual(dst, dst, condition), sample])
            )
        self.middle = nn.ModuleList(Residual(last, last, condition) for _ in range(2))
        self.up = nn.ModuleList()
        for src, dst in ((last, middle), (middle, first)):
            self.up.append(
                nn.ModuleList(
                    [
                        Residual(2 * src, dst, condition),
                        Residual(dst, dst, condition),
                        nn.ConvTranspose1d(dst, dst, 4, 2, 1),
                    ]
                )
            )
        self.readout = nn.Sequential(conv(first, first), nn.Conv1d(first, action_dim, 1))

    def forward(self, noisy, step, obs):
        angles = step.reshape(-1, 1) * self.frequencies
        context = torch.cat(
            (self.time(torch.cat((angles.sin(), angles.cos()), 1)).expand(len(obs), -1), obs), 1
        )
        x = F.pad(noisy.transpose(1, 2), (0, (-noisy.shape[1]) % 4), mode="replicate")
        skips = []
        for first, second, down in self.down:
            x = second(first(x, context), context)
            skips.append(x)
            x = down(x)
        for block in self.middle:
            x = block(x, context)
        for first, second, up in self.up:
            x = up(second(first(torch.cat((x, skips.pop()), 1), context), context))
        return self.readout(x).transpose(1, 2)[:, : noisy.shape[1]]


class DiffusionPolicy(nn.Module):
    def __init__(self, obs_dim, action_dim, chunk):
        super().__init__()
        self.action_dim, self.chunk = action_dim, chunk
        self.noise = NoisePredictor(obs_dim, action_dim)
        self.scheduler = DDPMScheduler(
            num_train_timesteps=DIFFUSION_STEPS,
            beta_schedule="squaredcos_cap_v2",
            prediction_type="epsilon",
            clip_sample=True,
        )

    def loss(self, obs, actions, valid):
        noise = torch.randn_like(actions)
        step = torch.randint(DIFFUSION_STEPS, (len(obs),), device=obs.device)
        noisy = self.scheduler.add_noise(actions, noise, step)
        return masked_mean((self.noise(noisy, step, obs) - noise).square(), valid)

    def forward(self, obs):
        x = obs.new_empty(len(obs), self.chunk, self.action_dim).normal_()
        self.scheduler.set_timesteps(DIFFUSION_STEPS, device=obs.device)
        for step in self.scheduler.timesteps:
            prediction = self.noise(x, step, obs)
            x = self.scheduler.step(prediction, step, x).prev_sample
        return x
