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

import diffusers
import mlflow
import torch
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

from src.dataset.dance_video_test_batch import HumanDanceVideoDataset
from src.models.mutual_self_attention import ReferenceAttentionControl
from src.models.pose_guider import PoseGuider
from src.models.unet_2d_condition import UNet2DConditionModel
from src.models.unet_i2vgen_xl import I2VGenXLUNet

from src.pipelines.pipeline_audio2i2v_audio_cvvae import Audio2I2VGenXLPipeline

from src.utils.util import (
    delete_additional_ckpt,
    import_filename,
    read_frames,
    save_videos_grid,
    seed_everything,
)

from src.utils.util_vis import (
    attn_maps,
    cross_attn_init,
    register_cross_attention_hook,
    set_layer_with_name_and_path,
    save_by_timesteps_and_path,
    save_by_timesteps,
    save_by_timesteps_and_path_i2v,
    save_by_timesteps_i2v
)

from src.models.motion_transformer_wocfg import UniDiffuser
from src.models.cvvae.modeling_vae import CVVAEModel

from diffusers.models import AutoencoderKLTemporalDecoder 

from moviepy.editor import ImageSequenceClip
import numpy as np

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
        denoising_unet: I2VGenXLUNet,
        audio_motion: UniDiffuser=None,
    ):
        super().__init__()
        self.denoising_unet = denoising_unet
        self.audio_motion = audio_motion

    def forward(
        self,
        noisy_latents,
        timesteps,
        ref_image_latents,
        clip_image_embeds,
        image_latents,
        x_t_motion,
        timesteps0,
        model_kwargs,
        appearance_tensor,
        n_sample_frames,
        indices = None,
        uncond_fwd: bool = False,
    ):

        assert timesteps == timesteps0
             
        audio_pred, final_h = self.audio_motion(x_start, timesteps0, **model_kwargs)

        fps_tensor = torch.tensor([n_sample_frames]).cuda()
        fps_tensor = fps_tensor.repeat(final_h.shape[0], 1).ravel().to(dtype=torch.float16)

        model_pred = self.denoising_unet(
            noisy_latents,
            timesteps,
            fps=fps_tensor,
            encoder_hidden_states=final_h,
            image_latents=image_latents,
            image_embeddings=clip_image_embeds,
            ref_images=appearance_tensor
        ).sample

        return audio_pred, model_pred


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


def log_validation_ori(
    vae,
    image_enc,
    net,
    scheduler,
    accelerator,
    width,
    height,
    x_start, 
    timesteps0, 
    model_kwargs,
    ref_image_pil,
    clip_ref_img,
    clip_length=16,
    generator=None,
    pkl_save = '',
):
    logger.info("Running validation... ")

    ori_net = accelerator.unwrap_model(net)
    denoising_unet = ori_net.denoising_unet
    audio_motion = ori_net.audio_motion

    if generator is None:
        generator = torch.manual_seed(42)
    tmp_denoising_unet = copy.deepcopy(denoising_unet)
    tmp_denoising_unet = tmp_denoising_unet.to(dtype=torch.float16)

    pipe = Audio2I2VGenXLPipeline(
        vae=vae,
        image_encoder=image_enc,
        unet=tmp_denoising_unet,
        scheduler=scheduler,
        audio_motion=audio_motion
    )

    results = []

    motion_latents, pipeline_output = pipe(
        ref_image = ref_image_pil,
        clip_image = clip_ref_img,
        width = width,
        height = height,
        target_fps = clip_length,
        num_frames = clip_length,
        num_inference_steps = 50,
        guidance_scale = 3.5,
        x_start = x_start, 
        timesteps0 = timesteps0, 
        model_kwargs = model_kwargs,
        generator = generator,
        pkl_save = pkl_save
    )
    video = pipeline_output.frames

    results.append({"name": "test.mp4", "vid": video})

    del tmp_denoising_unet
    del pipe
    torch.cuda.empty_cache()

    return motion_latents, results

def log_validation(
    vae,
    image_enc,
    net,
    scheduler,
    accelerator,
    width,
    height,
    x_start, 
    timesteps0, 
    model_kwargs,
    ref_image_pil,
    clip_ref_img,
    clip_length=16,
    generator=None,
    pkl_save = '',
):
    logger.info("Running validation... ")

    ori_net = accelerator.unwrap_model(net)
    denoising_unet = ori_net.denoising_unet
    audio_motion = ori_net.audio_motion

    if generator is None:
        generator = torch.manual_seed(42)
    tmp_denoising_unet = copy.deepcopy(denoising_unet)
    tmp_denoising_unet = tmp_denoising_unet.to(dtype=torch.float16)

    cross_attn_init()

    pipe = Audio2I2VGenXLPipeline(
        vae=vae,
        image_encoder=image_enc,
        unet=tmp_denoising_unet,
        scheduler=scheduler,
        audio_motion=audio_motion
    )

    results = []

    motion_latents, pipeline_output = pipe(
        ref_image = ref_image_pil,
        clip_image = clip_ref_img,
        width = width,
        height = height,
        target_fps = clip_length,
        num_frames = clip_length,
        num_inference_steps = 50,
        guidance_scale = 3.5,
        x_start = x_start, 
        timesteps0 = timesteps0, 
        model_kwargs = model_kwargs,
        generator = generator,
        pkl_save = pkl_save
    )
    video = pipeline_output.frames

    results.append({"name": "test.mp4", "vid": video})

    del tmp_denoising_unet
    del pipe
    torch.cuda.empty_cache()

    return motion_latents, results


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
        cache_dir = './cache/')
    train_noise_scheduler = DDIMScheduler.from_pretrained(
        pretrained_model_name_or_path, subfolder="scheduler", 
        cache_dir = './cache/')

    image_enc = CLIPVisionModelWithProjection.from_pretrained(
        pretrained_model_name_or_path, subfolder="image_encoder", 
        cache_dir = './cache/'
        ).to(dtype=weight_dtype, device="cuda")

    vae = CVVAEModel.from_pretrained(
        'AILab-CVC/CV-VAE',subfolder="vae3d",
        torch_dtype=torch.float16,
        cache_dir='./cache/').to("cuda", dtype=weight_dtype)

    denoising_unet = I2VGenXLUNet.from_pretrained(
        pretrained_model_name_or_path, subfolder="unet",
        cache_dir = './cache/'
        ,low_cpu_mem_usage=False, device_map=None).to(device="cuda")

    vae.requires_grad_(False)
    image_enc.requires_grad_(False)

    # Explictly declare training models
    denoising_unet.requires_grad_(True)

    audio_motion = UniDiffuser(
        input_feats=232,
        audio_dim=128,
        aud_latent_dim=256,
        style_dim=7,
        num_frames=1,
        num_layers=8,
        latent_dim=512,
        no_clip=False,
        no_eff=False,
        pe_type='pe_sinu')
    audio_motion.requires_grad_(True)

    net = Net(
        denoising_unet,
        audio_motion,
    )

    if cfg.solver.enable_xformers_memory_efficient_attention:
        if is_xformers_available():
            denoising_unet.enable_xformers_memory_efficient_attention()
        else:
            raise ValueError(
                "xformers is not available. Make sure it is installed correctly"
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
        [
            {"params": list(set(trainable_params) - set(audio_params))},
            {"params": audio_params, "lr": 1e-6}
        ],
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
        start = cfg.start,
        end = cfg.end,
        mean_std_file=cfg.mean_std_file,
    )
    train_dataloader = torch.utils.data.DataLoader(
        train_dataset, batch_size=cfg.data.train_bs, shuffle=True, num_workers=4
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

        accelerator.load_state(os.path.join(save_dir, cfg.resume_from_checkpoint), strict=False)

    for epoch in range(1):
        train_loss = 0.0
        t_data_start = time.time()
        for step, batch in enumerate(train_dataloader):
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

                audio_emb = audio_emb.detach().float()
                motions = motions.detach().float()
                p_id = p_id.detach().float()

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

                generator = torch.Generator(device=accelerator.device)
                generator.manual_seed(cfg.seed)
                motion_latents, sample_dicts = log_validation(
                    vae=vae,
                    image_enc=image_enc,
                    net=net,
                    scheduler=val_noise_scheduler,
                    accelerator=accelerator,
                    width=cfg.data.train_width,
                    height=cfg.data.train_height,
                    clip_length=audio_emb.shape[1],
                    generator=generator,
                    x_start = x_start, 
                    timesteps0 = timesteps0, 
                    model_kwargs = model_kwargs,
                    ref_image_pil = batch["pixel_values_ref_img"],
                    clip_ref_img = batch["clip_ref_img"],
                    pkl_save = cfg.pkl_save,
                )

                for sample_id, sample_dict in enumerate(sample_dicts):
                    sample_name = sample_dict["name"]
                    vid = sample_dict["vid"]

                    frames = [np.array(img) for img in vid[0]]
                    clip = ImageSequenceClip(frames, fps=30)
                    os.makedirs('gen_videos/'+cfg.outname, exist_ok=True)
                    out_name = batch['video_dir'][0].split('/')[-1].replace('.mp4', '_gen.mp4')
                    clip.write_videofile('gen_videos/'+cfg.outname+out_name, codec="libx264")


def save_checkpoint(model, save_dir, prefix, ckpt_num, total_limit=None):
    save_path = osp.join(save_dir, f"{prefix}-{ckpt_num}.pth")

    if total_limit is not None:
        checkpoints = os.listdir(save_dir)
        checkpoints = [d for d in checkpoints if d.startswith(prefix)]
        checkpoints = sorted(
            checkpoints, key=lambda x: int(x.split("-")[1].split(".")[0])
        )

        if len(checkpoints) >= total_limit:
            num_to_remove = len(checkpoints) - total_limit + 1
            removing_checkpoints = checkpoints[0:num_to_remove]
            logger.info(
                f"{len(checkpoints)} checkpoints already exist, removing {len(removing_checkpoints)} checkpoints"
            )
            logger.info(f"removing checkpoints: {', '.join(removing_checkpoints)}")

            for removing_checkpoint in removing_checkpoints:
                removing_checkpoint = os.path.join(save_dir, removing_checkpoint)
                os.remove(removing_checkpoint)

    mm_state_dict = OrderedDict()
    state_dict = model.state_dict()
    for key in state_dict:
        if "motion_module" in key:
            mm_state_dict[key] = state_dict[key]

    torch.save(mm_state_dict, save_path)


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
