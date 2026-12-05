"""Train and reload chunk policies using statistics fitted on the training split."""

from itertools import islice
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

import torch

from .data import Chunks, episodes, stats
from .parameters import EMA_POWER, LOG_EVERY, TRAIN_FRACTION, TRAINING, WARMUP_CAP, WARMUP_FRACTION
from .policies import make_policy


def train(
    source, output, method, seed, steps, batch_size, chunk, limit, device, lr, microbatch, epochs=None
):
    torch.manual_seed(seed)
    data = list(islice(episodes(source), limit))
    order = torch.randperm(len(data)).tolist()
    split = max(1, int(TRAIN_FRACTION * len(data)))
    training = Chunks([data[i] for i in order[:split]], chunk)
    held_out = [data[i] for i in order[split:]]
    validation = Chunks(held_out, chunk) if held_out else None
    obs_center, obs_scale = stats(training.obs, method)
    act_center, act_scale = stats(training.action, method)
    norm = dict(obs_center=obs_center, obs_scale=obs_scale, act_center=act_center, act_scale=act_scale)
    for dataset in (training, validation):
        if dataset is not None:
            dataset.obs = (dataset.obs - obs_center) / obs_scale
            dataset.action = (dataset.action - act_center) / act_scale
    config = dict(method=method, obs_dim=len(obs_center), action_dim=len(act_center), chunk=chunk)
    model = make_policy(**config).to(device)
    parameters = TRAINING[method]
    algorithm = torch.optim.Adam if method == "mlp" else torch.optim.AdamW
    lr = parameters.learning_rate if lr is None else lr
    decay = parameters.weight_decay
    optimizer = algorithm(model.parameters(), lr=lr, weight_decay=decay)
    batch_size = batch_size or parameters.batch
    microbatch = microbatch or parameters.microbatch
    if epochs is not None:
        steps = epochs * ceil(len(training) / batch_size)

    def shuffled_batches():
        while True:
            yield from torch.randperm(len(training)).split(batch_size)

    def loss_for(dataset, indices):
        return model.loss(*(item.to(device) for item in dataset.batch(indices)))

    ema = schedule = None
    if method == "diffusion":
        from diffusers.optimization import get_scheduler
        from diffusers.training_utils import EMAModel

        ema = EMAModel(model.parameters(), power=EMA_POWER, use_ema_warmup=True)
        schedule = get_scheduler(
            "cosine",
            optimizer,
            num_warmup_steps=min(WARMUP_CAP, int(steps * WARMUP_FRACTION)),
            num_training_steps=steps,
        )
    batches = shuffled_batches()
    for step in range(steps):
        indices = next(batches)
        optimizer.zero_grad(set_to_none=True)
        total_loss = torch.zeros((), device=device)
        for subset in indices.split(microbatch):
            loss = loss_for(training, subset) * (len(subset) / len(indices))
            loss.backward()
            total_loss += loss.detach()
        optimizer.step()
        if ema is not None:
            schedule.step()
            ema.step(model.parameters())
        if step == 0 or (step + 1) % LOG_EVERY == 0:
            print(f"step {step + 1}  training loss {total_loss.item():.5f}", flush=True)
    if ema is not None:
        ema.copy_to(model.parameters())
    model.eval()
    metrics = dict(
        trajectories=len(data),
        train_trajectories=split,
        train_frames=len(training),
        seed=seed,
        steps=steps,
        batch_size=batch_size,
        microbatch=microbatch,
        learning_rate=lr,
        optimizer=algorithm.__name__,
        weight_decay=decay,
    )
    if validation is not None:
        with torch.no_grad():
            total = 0.0
            for subset in torch.arange(len(validation)).split(microbatch):
                total += loss_for(validation, subset).item() * len(subset)
            metrics["validation_loss"] = total / len(validation)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        checkpoint = Path(staging) / "policy.pt"
        torch.save(
            dict(config=config, normalization=norm, weights=model.state_dict(), training=metrics),
            checkpoint,
        )
        checkpoint.replace(output)
    return metrics


class Policy:
    def __init__(self, checkpoint, device):
        saved = torch.load(checkpoint, map_location=device, weights_only=True)
        self.config = saved["config"]
        self.training_info = saved.get("training", {})
        self.model = make_policy(**self.config).to(device).eval()
        self.model.load_state_dict(saved["weights"])
        self.norm = saved["normalization"]

    @torch.inference_mode()
    def __call__(self, obs):
        norm = self.norm
        actions = self.model((obs - norm["obs_center"]) / norm["obs_scale"])
        return actions * norm["act_scale"] + norm["act_center"]
