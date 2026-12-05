import torch
from pytorch_lightning.callbacks import Callback


class CUDAMemoryLoggingCallback(Callback):
    def __init__(self):
        pass

    def on_train_batch_end(self, trainer, pl_module, outputs, batch, batch_idx):
        self._log_cuda_memory(trainer)

    def on_validation_batch_end(self, trainer, pl_module, outputs, batch, batch_idx, dataloader_idx=0):
        self._log_cuda_memory(trainer)

    def _log_cuda_memory(self, trainer):
        # Get CUDA memory stats
        memory_allocated = torch.cuda.memory_allocated() / 1e9  # in GB
        memory_reserved = torch.cuda.memory_reserved() / 1e9  # in GB

        # Log memory usage into TensorBoard
        trainer.logger.experiment.add_scalar("Memory Allocated (GB)", memory_allocated, global_step=trainer.global_step)
        trainer.logger.experiment.add_scalar("Memory Reserved (GB)", memory_reserved, global_step=trainer.global_step)
