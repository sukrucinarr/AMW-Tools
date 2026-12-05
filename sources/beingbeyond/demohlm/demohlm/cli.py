"""Generate trajectories from the bundled references, train a policy or evaluate it."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from .learning.parameters import ACTION_CHUNK, TRAINING
from .settings import (
    BUNDLED_REFERENCES,
    DEMONSTRATIONS,
    EVALUATION_HORIZON,
    EVALUATION_SEEDS,
    EVALUATION_TRIALS,
    SYNTHESIS_HORIZON,
    TRAINING_SEED,
    TRAINING_UPDATES,
)
from .sim.scenes import REGIONS, TASKS

DEFAULT_GENERATION_BATCH = 128
DEFAULT_EVALUATION_BATCH = 256


def positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def parse_args():
    parser = argparse.ArgumentParser(prog="demohlm")
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate", help="replay a task's bundled reference in randomized scenes")
    gen.add_argument("output", type=Path, help="new directory for trajectory shards")
    gen.add_argument("--ik-workers", type=positive_int, help="full-mesh IK processes")
    gen.add_argument("--ik-iterations", type=positive_int, help="override the task's released IK setting")
    gen.add_argument("--seed", type=int, default=0)
    gen.add_argument("--successes", type=int, help="stop after a batch reaches this number of successes")

    train = commands.add_parser("train", help="train from generated trajectories")
    train.add_argument("data", type=Path)
    train.add_argument("output", type=Path)
    train.add_argument("--method", choices=TRAINING, default="act")
    duration = train.add_mutually_exclusive_group()
    duration.add_argument("--steps", type=positive_int, default=TRAINING_UPDATES, help="optimizer updates")
    duration.add_argument("--epochs", type=positive_int, help="complete passes over training frames")
    train.add_argument("--chunk", type=int, default=ACTION_CHUNK)
    train.add_argument("--batch-size", type=int)
    train.add_argument("--microbatch", type=int, help="samples per gradient accumulation pass")
    train.add_argument("--trajectories", type=int, help="use a prefix of successful trajectories")
    train.add_argument("--lr", type=float)
    train.add_argument("--seed", type=int, default=TRAINING_SEED)

    ev = commands.add_parser("evaluate", help="measure policy success in fresh simulator scenes")
    ev.add_argument("checkpoint", type=Path)
    ev.add_argument("--output", type=Path, help="write per-seed counts and rates as JSON")
    ev.add_argument("--pose-source", choices=("state", "foundationpose++"), default="state")
    ev.add_argument("--seeds", nargs="+", type=int, default=EVALUATION_SEEDS)
    ev.add_argument("--execute", type=int, help="commands executed between policy queries")
    for command, tasks, horizon, trials in (
        (gen, BUNDLED_REFERENCES, SYNTHESIS_HORIZON, DEFAULT_GENERATION_BATCH),
        (ev, TASKS, EVALUATION_HORIZON, EVALUATION_TRIALS),
    ):
        command.add_argument("--task", required=True, choices=tasks)
        command.add_argument("--envs", type=int, help="simultaneous simulator environments")
        command.add_argument("--trials", type=int, default=trials, help="rollouts per seed")
        command.add_argument("--horizon", type=int, default=horizon, help="maximum policy ticks")
        command.add_argument("--region", choices=REGIONS, help="initial robot and object pose distribution")
    for command in (train, gen, ev):
        command.add_argument("--device", default="cuda:0")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.command == "train":
        from .learning.train import train

        metrics = train(
            args.data,
            args.output,
            args.method,
            args.seed,
            args.steps,
            args.batch_size,
            args.chunk,
            args.trajectories,
            args.device,
            args.lr,
            args.microbatch,
            epochs=args.epochs,
        )
        print(json.dumps(metrics, indent=2))
        return

    # Isaac Gym must initialize before PyTorch.
    from .sim.environment import Simulation

    generating = args.command == "generate"
    pose_source = "state" if generating else args.pose_source
    batch = DEFAULT_GENERATION_BATCH if generating else DEFAULT_EVALUATION_BATCH
    count = min(args.envs or (1 if pose_source == "foundationpose++" else batch), args.trials)
    env = Simulation(args.task, count, args.device, args.region, pose_source)
    try:
        if generating:
            import numpy as np

            from .synthesis.generation import generate

            reference = DEMONSTRATIONS / (args.task + ".npz")
            iterations = args.ik_iterations or BUNDLED_REFERENCES[args.task]["ik_iterations"]
            with np.load(reference) as demo:
                generate(
                    env,
                    demo,
                    args.output,
                    args.trials,
                    args.horizon,
                    args.seed,
                    args.successes,
                    args.ik_workers,
                    sha256(reference.read_bytes()).hexdigest(),
                    iterations,
                )
        else:
            from .learning.evaluation import evaluate
            from .learning.train import Policy

            policy = Policy(args.checkpoint, args.device)
            execute = args.execute or TRAINING[policy.config["method"]].execute
            result = evaluate(
                env, policy, args.trials, args.seeds, args.horizon, min(execute, policy.config["chunk"])
            )
            result.update(
                checkpoint=str(args.checkpoint),
                training=policy.training_info,
                region=args.region,
                pose_source=pose_source,
                physics=env.physics,
                scene_initialization="fresh_simulation_per_batch",
                parallel_envs=count,
            )
            report = json.dumps(result, indent=2)
            print(report)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(report + "\n")
    finally:
        env.close()


if __name__ == "__main__":
    main()
