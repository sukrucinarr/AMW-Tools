import inspect
import torch
from typing import List, Optional, Union, Tuple, Dict, Any

from diffusers.models import DiTTransformer2DModel
from diffusers.schedulers import DDPMScheduler
from diffusers import DiffusionPipeline
from diffusers import RePaintScheduler
from diffusers.configuration_utils import FrozenDict

from pritti.autoencoder.modeling.models.lvae.lvae_wrapper import LVAEDecoderWrapper
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector


class LDMPipeline(DiffusionPipeline):
    """Latent Diffusion Model pipeline for generation."""

    def __init__(
        self,
        decoder: LVAEDecoderWrapper,
        transformer: DiTTransformer2DModel,
        scheduler: DDPMScheduler,
    ):
        """
        Initializes diffusion pipeline.
        :param decoder: decoder module of raster-vector autoencoder
        :param transformer: diffusion transformer
        :param scheduler: noise schedular
        """
        super().__init__()
        self.register_modules(decoder=decoder, transformer=transformer, scheduler=scheduler)

    @torch.no_grad()
    def __call__(
        self,
        class_labels: List[int],
        num_inference_timesteps: int = 50,
        guidance_scale: float = 4.0,
        generator: Optional[Union[torch.Generator, List[torch.Generator]]] = None,
        eta: float = 0.0,
        num_classes: int = 3,
    ) -> Tuple[List[Raster], List[PrimitiveVector]]:
        """
        Generates a batch of primitive vectors.
        :param class_labels: list of integers for classes to generate.
        :param num_inference_timesteps: iterative diffusion steps, defaults to 50
        :param guidance_scale: scale for classifier-free guidance, defaults to 4.0
        :param generator: optional torch generator, defaults to None
        :param eta: noise multiplier, defaults to 0.0
        :param num_classes: number of classes, defaults to 4
        :return: list of primitive vector dataclass
        """

        batch_size = len(class_labels)
        class_labels = torch.tensor(class_labels, device=self.device).reshape(-1)
        class_null = torch.tensor([num_classes] * batch_size, device=self.device)
        class_labels_input = torch.cat([class_labels, class_null], 0) if guidance_scale > 1 else class_labels

        latents = torch.randn(
            (
                batch_size,
                self.transformer.config.in_channels,
                self.transformer.config.sample_size,
                self.transformer.config.sample_size,
            ),
            generator=generator,
            device=self.device,
        )

        # scale the initial noise by the standard deviation required by the scheduler
        noisy_latents = torch.cat([latents] * 2) if guidance_scale > 1 else latents
        noisy_latents = noisy_latents * self.scheduler.init_noise_sigma

        self.scheduler.set_timesteps(num_inference_timesteps, device=self.device)

        # prepare extra kwargs for the scheduler step, since not all schedulers have the same signature
        accepts_eta = "eta" in set(inspect.signature(self.scheduler.step).parameters.keys())

        extra_kwargs = {}
        if accepts_eta:
            extra_kwargs["eta"] = eta

        for t in self.progress_bar(self.scheduler.timesteps):

            # scale the model input
            if guidance_scale > 1:
                half = noisy_latents[: len(noisy_latents) // 2]
                noisy_latents = torch.cat([half, half], dim=0)
            noisy_latents = self.scheduler.scale_model_input(noisy_latents, t)

            # predict the noise residual
            model_input = noisy_latents

            noise_prediction = self.transformer(
                hidden_states=model_input,
                class_labels=class_labels_input,
                timestep=t.unsqueeze(0),
            ).sample

            # perform guidance
            if guidance_scale > 1:
                cond_eps, uncond_eps = torch.split(noise_prediction, len(noise_prediction) // 2, dim=0)
                half_eps = uncond_eps + guidance_scale * (cond_eps - uncond_eps)
                noise_prediction = torch.cat([half_eps, half_eps], dim=0)

            # compute the previous noisy sample x_t -> x_t-1
            noisy_latents = self.scheduler.step(noise_prediction, t, noisy_latents, **extra_kwargs).prev_sample

        # split the latent into the two halves
        if guidance_scale > 1:
            noisy_latents, _ = noisy_latents.chunk(2, dim=0)

        # convert the vectors to images
        raster_output, vector_output = self.decoder.decode(noisy_latents)
        raster_output_unpacked = raster_output.unpack()
        vector_output_unpacked = vector_output.unpack()

        return raster_output_unpacked, vector_output_unpacked

    # Copied from diffusers.pipelines.stable_diffusion.pipeline_stable_diffusion.StableDiffusionPipeline.prepare_extra_step_kwargs
    def prepare_extra_step_kwargs(self, generator, eta):
        # prepare extra kwargs for the scheduler step, since not all schedulers have the same signature
        # eta (η) is only used with the DDIMScheduler, it will be ignored for other schedulers.
        # eta corresponds to η in DDIM paper: https://arxiv.org/abs/2010.02502
        # and should be between [0, 1]

        accepts_eta = "eta" in set(inspect.signature(self.scheduler.step).parameters.keys())
        extra_step_kwargs = {}
        if accepts_eta:
            extra_step_kwargs["eta"] = eta

        # check if the scheduler accepts generator
        accepts_generator = "generator" in set(inspect.signature(self.scheduler.step).parameters.keys())
        if accepts_generator:
            extra_step_kwargs["generator"] = generator
        return extra_step_kwargs

    @torch.no_grad()
    def inpaint(
        self,
        gt_labels: List[int],
        gt_masks: torch.Tensor,
        gt_latents: torch.Tensor,
        scheduler_config: Union[FrozenDict, Dict[str, Any]],
        guidance_scale: float = 4.0,
        num_inference_timesteps: int = 50,
        num_classes: int = 3,
        jump_length: Optional[int] = 10,
        jump_n_sample: Optional[int] = 10,
        eta: float = 0.0,
        generator: Optional[Union[torch.Generator, List[torch.Generator]]] = None,
        **kwargs,
    ) -> Tuple[List[torch.Tensor], List[Raster], List[PrimitiveVector]]:

        device = self.device
        batch_size = len(gt_labels)
        class_labels = torch.tensor(gt_labels, device=device).reshape(-1)
        class_null = torch.tensor([num_classes] * batch_size, device=device)

        do_classifier_free_guidance = guidance_scale > 1
        class_labels_input = torch.cat([class_labels, class_null], 0) if do_classifier_free_guidance else class_labels

        latents = torch.randn(
            (
                batch_size,
                self.transformer.config.in_channels,
                self.transformer.config.sample_size,
                self.transformer.config.sample_size,
            ),
            generator=generator,
            device=self.device,
        )

        # scale the initial noise by the standard deviation required by the scheduler
        noisy_latents = torch.cat([latents] * 2) if do_classifier_free_guidance else latents
        noisy_latents = noisy_latents * self.scheduler.init_noise_sigma

        gt_latents = torch.cat([gt_latents] * 2) if do_classifier_free_guidance else gt_latents
        gt_masks = torch.cat([gt_masks] * 2) if do_classifier_free_guidance else gt_masks

        self.scheduler = RePaintScheduler.from_config(scheduler_config)
        self.scheduler.set_timesteps(num_inference_timesteps, jump_length, jump_n_sample, device)
        self.scheduler.eta = eta

        timesteps = self.scheduler.timesteps

        extra_step_kwargs = self.prepare_extra_step_kwargs(generator, eta)

        t_last = timesteps[0] + 1

        with self.progress_bar(total=len(timesteps)) as progress_bar:
            for i, t in enumerate(timesteps):

                # scale the model input
                if do_classifier_free_guidance:
                    half = noisy_latents[: len(noisy_latents) // 2]
                    noisy_latents = torch.cat([half, half], dim=0)
                noisy_latents = self.scheduler.scale_model_input(noisy_latents, t)

                if t >= t_last:
                    # compute the reverse: x_t-1 -> x_t
                    noisy_latents = self.scheduler.undo_step(noisy_latents, t_last, generator)
                    progress_bar.update()
                    t_last = t
                    continue

                # predict the noise residual
                noise_pred = self.transformer(
                    hidden_states=noisy_latents,
                    class_labels=class_labels_input,
                    timestep=t.unsqueeze(0),
                ).sample

                # perform guidance
                if do_classifier_free_guidance:
                    cond_eps, uncond_eps = torch.split(noise_pred, len(noise_pred) // 2, dim=0)
                    half_eps = uncond_eps + guidance_scale * (cond_eps - uncond_eps)
                    noise_pred = torch.cat([half_eps, half_eps], dim=0)

                # compute the previous noisy sample x_t -> x_t-1
                noisy_latents = self.scheduler.step(
                    noise_pred,
                    t,
                    noisy_latents,
                    gt_latents,
                    gt_masks,
                    **extra_step_kwargs,
                ).prev_sample

                progress_bar.update()

                t_last = t

        # split the latent into the two halves
        if do_classifier_free_guidance:
            noisy_latents, _ = noisy_latents.chunk(2, dim=0)

        # 11. Post-processing
        raster_output, vector_output = self.decoder.decode(noisy_latents)
        raster_output_unpacked = raster_output.unpack()
        vector_output_unpacked = vector_output.unpack()

        latent_output_unpacked = [noisy_latents[i] for i in range(len(noisy_latents))]

        return latent_output_unpacked, raster_output_unpacked, vector_output_unpacked
