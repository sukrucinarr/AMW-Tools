import torch

import argparse
import copy
import logging
import math
import os
import os.path as osp
import random
import time
import warnings
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import wandb

import diffusers
import mlflow
import torch.nn as nn
import torch.nn.functional as F
import torch.utils.checkpoint
import transformers
from accelerate import Accelerator
from accelerate.logging import get_logger
from accelerate.utils import DistributedDataParallelKwargs
from diffusers import AutoencoderKL, DDIMScheduler, EulerDiscreteScheduler
from diffusers.optimization import get_scheduler
from diffusers.utils import check_min_version
from diffusers.utils.import_utils import is_xformers_available
from einops import rearrange
from omegaconf import OmegaConf
from PIL import Image
from torchvision import transforms
from tqdm.auto import tqdm
from transformers import CLIPVisionModelWithProjection

from src.dataset.dance_audio import HumanDanceVideoDataset
from src.models.mutual_self_attention import ReferenceAttentionControl
from src.models.pose_guider import PoseGuider
from src.models.unet_2d_condition import UNet2DConditionModel
from src.models.unet_i2vgen_xl import I2VGenXLUNet

from src.utils.util import (
    delete_additional_ckpt,
    import_filename,
    read_frames,
    save_videos_grid,
    seed_everything,
)

from src.models.motion_transformer_wocfg import UniDiffuser

from diffusers.models import AutoencoderKLTemporalDecoder 

warnings.filterwarnings("ignore")

# Will error if the minimal version of diffusers is not installed. Remove at your own risks.
check_min_version("0.10.0.dev0")

logger = get_logger(__name__, log_level="INFO")

from io import BytesIO
from typing import List, Union
def images_to_gif_bytes(images: List, duration: int = 1000) -> bytes:
    with BytesIO() as output_buffer:
        # Save the first image
        images[0].save(output_buffer,
                       format='GIF',
                       save_all=True,
                       append_images=images[1:],
                       duration=duration,
                       loop=0)  # 0 means the GIF will loop indefinitely

        # Get the byte array from the buffer
        gif_bytes = output_buffer.getvalue()

    return gif_bytes

import imageio
def save_video(video_frames, output_file):
    for batch_idx, batch_frames in enumerate(video_frames):
        with imageio.get_writer(f"{output_file}_{batch_idx}.mp4", fps=24) as writer:
            for frame in batch_frames:
                writer.append_data(imageio.v3.imread(frame))

def one_hot(ids, dim):
    ones_eye = torch.eye(dim).cuda()
    return (ones_eye[ids.long()].squeeze())


class HuberLoss(nn.Module):
    def __init__(self, beta=0.1, reduction="mean"):
        super(HuberLoss, self).__init__()
        self.beta = beta
        self.reduction = reduction
    
    def forward(self, outputs, targets):
        final_loss = F.smooth_l1_loss(outputs / self.beta, targets / self.beta, reduction=self.reduction) * self.beta
        return final_loss


def _extract_into_tensor(arr, broadcast_shape):
    """
    Extract values from a 1-D numpy array for a batch of indices.

    :param arr: the 1-D numpy array.
    :param broadcast_shape: a larger shape of K dimensions with the batch
                            dimension equal to the length of timesteps.
    :return: a tensor of shape [batch_size, 1, ...] where the shape has K dims.
    """
    while len(arr.shape) < len(broadcast_shape):
        arr = arr[..., None]
    return arr.expand(broadcast_shape)


class Net(nn.Module):
    def __init__(
        self,
        audio_motion: UniDiffuser=None,
    ):
        super().__init__()

        self.audio_motion = audio_motion

    def forward(
        self,
        timesteps,
        x_t_motion,
        timesteps0,
        model_kwargs,
        n_sample_frames,
    ):

        audio_pred, final_h = self.audio_motion(x_t_motion, timesteps0, **model_kwargs)
        
        if torch.isnan(audio_pred).any() or torch.isinf(audio_pred).any():
            print("audio_pred contains NaN or inf values.")
        
        return audio_pred


def compute_snr(noise_scheduler, timesteps):
    """
    Computes SNR as per
    https://github.com/TiankaiHang/Min-SNR-Diffusion-Training/blob/521b624bd70c67cee4bdf49225915f5945a872e3/guided_diffusion/gaussian_diffusion.py#L847-L849
    """
    alphas_cumprod = noise_scheduler.alphas_cumprod
    sqrt_alphas_cumprod = alphas_cumprod**0.5
    sqrt_one_minus_alphas_cumprod = (1.0 - alphas_cumprod) ** 0.5

    # Expand the tensors.
    # Adapted from https://github.com/TiankaiHang/Min-SNR-Diffusion-Training/blob/521b624bd70c67cee4bdf49225915f5945a872e3/guided_diffusion/gaussian_diffusion.py#L1026
    sqrt_alphas_cumprod = sqrt_alphas_cumprod.to(device=timesteps.device)[
        timesteps
    ].float()
    while len(sqrt_alphas_cumprod.shape) < len(timesteps.shape):
        sqrt_alphas_cumprod = sqrt_alphas_cumprod[..., None]
    alpha = sqrt_alphas_cumprod.expand(timesteps.shape)

    sqrt_one_minus_alphas_cumprod = sqrt_one_minus_alphas_cumprod.to(
        device=timesteps.device
    )[timesteps].float()
    while len(sqrt_one_minus_alphas_cumprod.shape) < len(timesteps.shape):
        sqrt_one_minus_alphas_cumprod = sqrt_one_minus_alphas_cumprod[..., None]
    sigma = sqrt_one_minus_alphas_cumprod.expand(timesteps.shape)

    # Compute SNR.
    snr = (alpha / sigma) ** 2
    return snr


def main(cfg):
    kwargs = DistributedDataParallelKwargs(find_unused_parameters=False)
    accelerator = Accelerator(
        gradient_accumulation_steps=cfg.solver.gradient_accumulation_steps,
        mixed_precision=cfg.solver.mixed_precision,
        log_with="mlflow",
        project_dir="./mlruns",
        kwargs_handlers=[kwargs],
    )

    # Make one log on every process with the configuration for debugging.
    logging.basicConfig(
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        datefmt="%m/%d/%Y %H:%M:%S",
        level=logging.INFO,
    )
    logger.info(accelerator.state, main_process_only=False)
    if accelerator.is_local_main_process:
        transformers.utils.logging.set_verbosity_warning()
        diffusers.utils.logging.set_verbosity_info()
    else:
        transformers.utils.logging.set_verbosity_error()
        diffusers.utils.logging.set_verbosity_error()

    # If passed along, set the training seed now.
    if cfg.seed is not None:
        seed_everything(cfg.seed)

    exp_name = cfg.exp_name
    save_dir = f"{cfg.output_dir}/{exp_name}"
    if accelerator.is_main_process:
        if not os.path.exists(save_dir):
            os.makedirs(save_dir)

    if cfg.weight_dtype == "fp16":
        weight_dtype = torch.float16
    elif cfg.weight_dtype == "fp32":
        weight_dtype = torch.float32
    else:
        raise ValueError(
            f"Do not support weight dtype: {cfg.weight_dtype} during training"
        )

    pretrained_model_name_or_path = "ali-vilab/i2vgen-xl"

    val_noise_scheduler = DDIMScheduler.from_pretrained(
        pretrained_model_name_or_path, subfolder="scheduler", 
        cache_dir = 'cache/')
    train_noise_scheduler = DDIMScheduler.from_pretrained(
        pretrained_model_name_or_path, subfolder="scheduler", 
        cache_dir = 'cache/')

    audio_motion = UniDiffuser(
        input_feats=232,
        audio_dim=128,
        aud_latent_dim=256,
        # style_dim=4,
        style_dim=7,
        num_frames=1,
        num_layers=8,
        latent_dim=512,
        no_clip=False,
        no_eff=False,
        pe_type='pe_sinu')
    audio_motion.requires_grad_(True)

    net = Net(
        audio_motion,
    )

    if cfg.solver.gradient_checkpointing:
        reference_unet.enable_gradient_checkpointing()
        denoising_unet.enable_gradient_checkpointing()

    if cfg.solver.scale_lr:
        learning_rate = (
            cfg.solver.learning_rate
            * cfg.solver.gradient_accumulation_steps
            * cfg.data.train_bs
            * accelerator.num_processes
        )
    else:
        learning_rate = cfg.solver.learning_rate

    # Initialize the optimizer
    if cfg.solver.use_8bit_adam:
        try:
            import bitsandbytes as bnb
        except ImportError:
            raise ImportError(
                "Please install bitsandbytes to use 8-bit Adam. You can do so by running `pip install bitsandbytes`"
            )

        optimizer_cls = bnb.optim.AdamW8bit
    else:
        optimizer_cls = torch.optim.AdamW

    trainable_params = list(filter(lambda p: p.requires_grad, net.parameters()))
    logger.info(f"Total trainable params {len(trainable_params)}")
    audio_params = list(filter(lambda p: p.requires_grad, net.audio_motion.parameters()))
    optimizer = optimizer_cls(
        trainable_params,
        lr=learning_rate,
        betas=(cfg.solver.adam_beta1, cfg.solver.adam_beta2),
        weight_decay=cfg.solver.adam_weight_decay,
        eps=cfg.solver.adam_epsilon,
    )

    # Scheduler
    lr_scheduler = get_scheduler(
        cfg.solver.lr_scheduler,
        optimizer=optimizer,
        num_warmup_steps=cfg.solver.lr_warmup_steps
        * cfg.solver.gradient_accumulation_steps,
        num_training_steps=cfg.solver.max_train_steps
        * cfg.solver.gradient_accumulation_steps,
    )

    train_dataset = HumanDanceVideoDataset(
        width=cfg.data.train_width,
        height=cfg.data.train_height,
        n_sample_frames=cfg.data.n_sample_frames,
        sample_rate=cfg.data.sample_rate,
        img_scale=(1.0, 1.0),
        data_meta_paths=cfg.data.meta_paths,
        mean_std_file = cfg.mean_std_file,
    )
    train_dataloader = torch.utils.data.DataLoader(
        train_dataset, batch_size=cfg.data.train_bs, shuffle=False, num_workers=4
    )

    # Prepare everything with our `accelerator`.
    (
        net,
        optimizer,
        train_dataloader,
        lr_scheduler,
    ) = accelerator.prepare(
        net,
        optimizer,
        train_dataloader,
        lr_scheduler,
    )

    # We need to recalculate our total training steps as the size of the training dataloader may have changed.
    num_update_steps_per_epoch = math.ceil(
        len(train_dataloader) / cfg.solver.gradient_accumulation_steps
    )
    # Afterwards we recalculate our number of training epochs
    num_train_epochs = math.ceil(
        cfg.solver.max_train_steps / num_update_steps_per_epoch
    )

    # We need to initialize the trackers we use, and also store our configuration.
    # The trackers initializes automatically on the main process.
    if accelerator.is_main_process:
        run_time = datetime.now().strftime("%Y%m%d-%H%M")
        accelerator.init_trackers(
            exp_name,
            init_kwargs={"mlflow": {"run_name": run_time}},
        )

        wandb.init(
        # set the wandb project where this run will be logged
        project="co speech",

        # track hyperparameters and run metadata
        config={
        "dataset": "",
        }
        )

    # Train!
    total_batch_size = (
        cfg.data.train_bs
        * accelerator.num_processes
        * cfg.solver.gradient_accumulation_steps
    )

    logger.info("***** Running training *****")
    logger.info(f"  Num examples = {len(train_dataset)}")
    logger.info(f"  Num Epochs = {num_train_epochs}")
    logger.info(f"  Instantaneous batch size per device = {cfg.data.train_bs}")
    logger.info(
        f"  Total train batch size (w. parallel, distributed & accumulation) = {total_batch_size}"
    )
    logger.info(
        f"  Gradient Accumulation steps = {cfg.solver.gradient_accumulation_steps}"
    )
    logger.info(f"  Total optimization steps = {cfg.solver.max_train_steps}")
    global_step = 0
    first_epoch = 0

    # Potentially load in the weights and states from a previous save
    if cfg.resume_from_checkpoint:
        if cfg.resume_from_checkpoint != "latest":
            resume_dir = cfg.resume_from_checkpoint
        else:
            resume_dir = save_dir
        # Get the most recent checkpoint
        dirs = os.listdir(resume_dir)
        dirs = [d for d in dirs if d.startswith("checkpoint")]
        dirs = sorted(dirs, key=lambda x: int(x.split("-")[1]))
        path = dirs[-1]
        accelerator.load_state(os.path.join(resume_dir, path))
        accelerator.print(f"Resuming from checkpoint {path}")
        global_step = int(path.split("-")[1])

        first_epoch = global_step // num_update_steps_per_epoch
        resume_step = global_step % num_update_steps_per_epoch

    # Only show the progress bar once on each machine.
    progress_bar = tqdm(
        range(global_step, cfg.solver.max_train_steps),
        disable=not accelerator.is_local_main_process,
    )
    progress_bar.set_description("Steps")

    save_epoch = 25

    for epoch in range(first_epoch, num_train_epochs):
        train_loss = 0.0
        epoch_loss = 0.0
        t_data_start = time.time()
        count=0
        for step, batch in enumerate(train_dataloader):
            count+=1
            t_data = time.time() - t_data_start
            with accelerator.accumulate(net):

                #################################### this is start #################################
                tar_pose = batch['audio_motion']["poses"]
                
                in_facial = batch['audio_motion']["expression"]
                motions = torch.cat((tar_pose, in_facial), dim=-1)

                audio_emb = batch['audio_motion']["aud_feat"]
                add_cond = {}
                add_cond["pretrain_aud_feat"] = batch['audio_motion']["pretrain_aud_feat"]

                p_id = batch['audio_motion']["speaker"] - 20
                p_id = one_hot(p_id, 7)

                batch_data = [audio_emb, motions, p_id]

                inpaint_dict = {}
                inpaint_dict['gt'] = motions
                inpaint_dict['outpainting_mask'] = torch.zeros_like(motions, dtype=torch.bool,
                                                device=motions.device)  # Do inpainting/generation in those frames
                inpaint_dict['outpainting_mask'][..., :10, :] = True  # True means use gt motion 

                x_start = motions
                B, T = x_start.shape[:2]
                
                cur_len = torch.LongTensor([T for ii in range(B)])

                model_kwargs={
                    "audio_emb": audio_emb, 
                    "length": cur_len, 
                    "person_id": p_id,
                    "add_cond": add_cond,
                    "y": inpaint_dict,
                    "pe_type": 'pe_sinu'
                }

                timesteps = torch.randint(
                    0,
                    train_noise_scheduler.num_train_timesteps,
                    (B,),
                    device=x_start.device,
                )
                timesteps0 = timesteps.long()

                noise_motion = torch.randn_like(x_start)
                x_t_motion, sqrt_recip_alphas_cumprod_t, sqrt_recipm1_alphas_cumprod_t = train_noise_scheduler.add_noise_sheg(
                    x_start, noise_motion, timesteps0
                )

                gesture, expression = torch.split(x_start, 129, dim=-1)
                sqrt_recip_alphas_cumprod_t1 = _extract_into_tensor(sqrt_recip_alphas_cumprod_t, expression.shape)
                sqrt_recipm1_alphas_cumprod_t1 = _extract_into_tensor(sqrt_recipm1_alphas_cumprod_t, expression.shape)
                sqrt_alphas = [sqrt_recip_alphas_cumprod_t1, sqrt_recipm1_alphas_cumprod_t1]
                model_kwargs["sqrt_alphas"] = sqrt_alphas

                sqrt_recip_alphas_cumprod_t_whole = _extract_into_tensor(sqrt_recip_alphas_cumprod_t, x_start.shape)
                sqrt_recipm1_alphas_cumprod_t_whole = _extract_into_tensor(sqrt_recipm1_alphas_cumprod_t, x_start.shape)
                sqrt_alphas_whole = [sqrt_recip_alphas_cumprod_t_whole, sqrt_recipm1_alphas_cumprod_t_whole]
                model_kwargs["sqrt_alphas_whole"] = sqrt_alphas_whole

                #################################### this is end #################################

                timesteps = timesteps.long()

                # Get the target for loss depending on the prediction type
                if train_noise_scheduler.prediction_type == "epsilon":
                    target_motion = noise_motion
                elif train_noise_scheduler.prediction_type == "v_prediction":

                    target_motion = train_noise_scheduler.get_velocity(
                        x_start, noise_motion, timesteps0
                    )
                else:
                    raise ValueError(
                        f"Unknown prediction type {train_noise_scheduler.prediction_type}"
                    )
                
                audio_pred = net(
                    timesteps,
                    x_t_motion,
                    timesteps0, 
                    model_kwargs,
                    n_sample_frames = cfg.data.n_sample_frames,
                )

                if cfg.snr_gamma == 0:

                    loss1 = F.mse_loss(
                        audio_pred.float(), target_motion.float(), reduction="mean"
                    )

                    loss = loss1
                else:
                    snr = compute_snr(train_noise_scheduler, timesteps)
                    if train_noise_scheduler.config.prediction_type == "v_prediction":
                        # Velocity objective requires that we add one to SNR values before we divide by them.
                        snr = snr + 1
                    mse_loss_weights = (
                        torch.stack(
                            [snr, cfg.snr_gamma * torch.ones_like(timesteps)], dim=1
                        ).min(dim=1)[0]
                        / snr
                    )

                    loss1 = F.mse_loss(
                        audio_pred.float(), target_motion.float(), reduction="none"
                    )
                    loss1 = (
                        loss1.mean(dim=list(range(1, len(loss1.shape))))
                        * mse_loss_weights
                    )
                    loss1 = loss1.mean()
                    
                    loss = loss1
                    
                # Gather the losses across all processes for logging (if we use distributed training).
                avg_loss = accelerator.gather(loss.repeat(cfg.data.train_bs)).mean()
                train_loss += avg_loss.item() / cfg.solver.gradient_accumulation_steps

                # Backpropagate
                accelerator.backward(loss)
                if accelerator.sync_gradients:
                    accelerator.clip_grad_norm_(
                        trainable_params,
                        cfg.solver.max_grad_norm,
                    )
                optimizer.step()
                lr_scheduler.step()
                optimizer.zero_grad()

            if accelerator.sync_gradients:
                progress_bar.update(1)
                global_step += 1
                accelerator.log({"train_loss": train_loss}, step=global_step)
                if accelerator.is_main_process:
                    wandb.log({"train_loss": train_loss}, step=global_step)
                epoch_loss += train_loss
                train_loss = 0.0

            logs = {
                "step_loss": loss.detach().item(),
                "lr": lr_scheduler.get_last_lr()[0],
                "td": f"{t_data:.2f}s",
            }
            t_data_start = time.time()
            progress_bar.set_postfix(**logs)

            if global_step >= cfg.solver.max_train_steps:
                break
        
        if accelerator.is_main_process:
            wandb.log({"epoch_loss": epoch_loss/count })

        # save model after each epoch
        if accelerator.is_main_process and epoch % save_epoch==0:
            save_path = os.path.join(save_dir, f"checkpoint-{global_step}")
            accelerator.save_state(save_path)
            # save motion module only
            unwrap_net = accelerator.unwrap_model(net)
            save_checkpoint(
                unwrap_net.audio_motion,
                save_dir,
                "audio_motion",
                global_step,
                total_limit=3,
            )

    # Create the pipeline using the trained modules and save it.
    accelerator.wait_for_everyone()
    accelerator.end_training()


def save_checkpoint(model, save_dir, prefix, ckpt_num, total_limit=None):
    save_path = osp.join(save_dir, f"{prefix}-{ckpt_num}.pth")

    state_dict = model.state_dict()

    torch.save(state_dict, save_path)


def decode_latents(vae, latents):
    video_length = latents.shape[2]
    latents = 1 / 0.18215 * latents
    latents = rearrange(latents, "b c f h w -> (b f) c h w")
    video = []
    for frame_idx in tqdm(range(latents.shape[0])):
        video.append(vae.decode(latents[frame_idx : frame_idx + 1]).sample)
    video = torch.cat(video)
    video = rearrange(video, "(b f) c h w -> b c f h w", f=video_length)
    video = (video / 2 + 0.5).clamp(0, 1)
    # we always cast to float32 as this does not cause significant overhead and is compatible with bfloa16
    video = video.cpu().float().numpy()
    return video


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="./configs/training/stage2.yaml")
    args = parser.parse_args()

    if args.config[-5:] == ".yaml":
        config = OmegaConf.load(args.config)
    elif args.config[-3:] == ".py":
        config = import_filename(args.config).cfg
    else:
        raise ValueError("Do not support this format config file")
    main(config)
