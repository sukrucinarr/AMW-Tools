"""Table II model dimensions and default optimizer settings."""

from dataclasses import dataclass

ACTION_CHUNK = 20
EXECUTION_HORIZON = 10
POSE_SIZE = 7
ACT_WIDTH = 512
ACT_HEADS = 8
ACT_FEEDFORWARD = 3200
ACT_ENCODER_LAYERS = 2
ACT_DECODER_LAYERS = 3
ACT_LATENT = 32
ACT_KL_WEIGHT = 10
MLP_WIDTHS = (512, 2048, 512)
DIFFUSION_STEPS = 100
DIFFUSION_TIME_DIM = 256
DIFFUSION_CHANNELS = (256, 512, 1024)
DIFFUSION_KERNEL = 5
DIFFUSION_GROUPS = 8
SINUSOID_BASE = 10000
EMA_POWER = 0.75
WARMUP_FRACTION = 0.1
WARMUP_CAP = 500
TRAIN_FRACTION = 0.9
LOG_EVERY = 100
MINIMUM_STD = 1e-2
MINIMUM_HALF_RANGE = 1e-5


@dataclass(frozen=True)
class TrainingParameters:
    batch: int
    microbatch: int
    learning_rate: float
    weight_decay: float
    execute: int


TRAINING = {
    "act": TrainingParameters(2048, 256, 5e-5, 0.01, EXECUTION_HORIZON),
    "mlp": TrainingParameters(512, 256, 5e-5, 0.0, EXECUTION_HORIZON),
    "diffusion": TrainingParameters(4096, 64, 1e-4, 1e-6, EXECUTION_HORIZON),
}
