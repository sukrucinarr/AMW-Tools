# Copyright (c) Facebook, Inc. and its affiliates.
# Licensed under the Apache License, Version 2.0.
"""ViT-B/8 backbone and the four-head PGM training objective.

The transformer implementation is derived from the DINO vision transformer.
"""

import math
import warnings
from functools import partial

import torch
from torch import nn


def _no_grad_trunc_normal_(tensor, mean, std, a, b):
    def norm_cdf(x):
        return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0

    if mean < a - 2 * std or mean > b + 2 * std:
        warnings.warn(
            "mean is more than 2 std from [a, b]; initialization may be incorrect",
            stacklevel=2,
        )

    with torch.no_grad():
        lower = norm_cdf((a - mean) / std)
        upper = norm_cdf((b - mean) / std)
        tensor.uniform_(2 * lower - 1, 2 * upper - 1)
        tensor.erfinv_()
        tensor.mul_(std * math.sqrt(2.0))
        tensor.add_(mean)
        tensor.clamp_(min=a, max=b)
        return tensor


def trunc_normal_(tensor, mean=0.0, std=1.0, a=-2.0, b=2.0):
    return _no_grad_trunc_normal_(tensor, mean, std, a, b)


def drop_path(x, drop_prob=0.0, training=False):
    if drop_prob == 0.0 or not training:
        return x
    keep_prob = 1 - drop_prob
    shape = (x.shape[0],) + (1,) * (x.ndim - 1)
    random_tensor = keep_prob + torch.rand(shape, dtype=x.dtype, device=x.device)
    random_tensor.floor_()
    return x.div(keep_prob) * random_tensor


class DropPath(nn.Module):
    def __init__(self, drop_prob=None):
        super().__init__()
        self.drop_prob = drop_prob

    def forward(self, x):
        return drop_path(x, self.drop_prob, self.training)


class Mlp(nn.Module):
    def __init__(
        self,
        in_features,
        hidden_features=None,
        out_features=None,
        act_layer=nn.GELU,
        drop=0.0,
    ):
        super().__init__()
        out_features = out_features or in_features
        hidden_features = hidden_features or in_features
        self.fc1 = nn.Linear(in_features, hidden_features)
        self.act = act_layer()
        self.fc2 = nn.Linear(hidden_features, out_features)
        self.drop = nn.Dropout(drop)

    def forward(self, x):
        x = self.fc1(x)
        x = self.act(x)
        x = self.drop(x)
        x = self.fc2(x)
        return self.drop(x)


class Attention(nn.Module):
    def __init__(
        self,
        dim,
        num_heads=8,
        qkv_bias=False,
        qk_scale=None,
        attn_drop=0.0,
        proj_drop=0.0,
    ):
        super().__init__()
        self.num_heads = num_heads
        head_dim = dim // num_heads
        self.scale = qk_scale or head_dim**-0.5
        self.qkv = nn.Linear(dim, dim * 3, bias=qkv_bias)
        self.attn_drop = nn.Dropout(attn_drop)
        self.proj = nn.Linear(dim, dim)
        self.proj_drop = nn.Dropout(proj_drop)

    def forward(self, x, mask=None):
        batch, token_count, channels = x.shape
        qkv = (
            self.qkv(x)
            .reshape(
                batch,
                token_count,
                3,
                self.num_heads,
                channels // self.num_heads,
            )
            .permute(2, 0, 3, 1, 4)
        )
        query, key, value = qkv[0], qkv[1], qkv[2]
        attention = (query @ key.transpose(-2, -1)) * self.scale

        if mask is not None:
            mask = mask.bool()
            if mask.shape[-1] != attention.shape[-1]:
                raise ValueError("attention mask has incorrect dimensions")
            pair_mask = mask[:, None, :] * mask[:, :, None]
            attention.masked_fill_(~pair_mask, float("-inf"))

        attention = attention.softmax(dim=-1)
        attention = self.attn_drop(attention)
        x = (attention @ value).transpose(1, 2).reshape(batch, token_count, channels)
        x = self.proj(x)
        return self.proj_drop(x), attention


class Block(nn.Module):
    def __init__(
        self,
        dim,
        num_heads,
        mlp_ratio=4.0,
        qkv_bias=False,
        qk_scale=None,
        drop=0.0,
        attn_drop=0.0,
        drop_path_rate=0.0,
        act_layer=nn.GELU,
        norm_layer=nn.LayerNorm,
    ):
        super().__init__()
        self.norm1 = norm_layer(dim)
        self.attn = Attention(
            dim,
            num_heads=num_heads,
            qkv_bias=qkv_bias,
            qk_scale=qk_scale,
            attn_drop=attn_drop,
            proj_drop=drop,
        )
        self.drop_path = (
            DropPath(drop_path_rate) if drop_path_rate > 0.0 else nn.Identity()
        )
        self.norm2 = norm_layer(dim)
        self.mlp = Mlp(
            in_features=dim,
            hidden_features=int(dim * mlp_ratio),
            act_layer=act_layer,
            drop=drop,
        )

    def forward(self, x, mask=None):
        residual, _ = self.attn(self.norm1(x), mask)
        x = x + self.drop_path(residual)
        return x + self.drop_path(self.mlp(self.norm2(x)))


class PatchEmbed(nn.Module):
    def __init__(self, img_size=224, patch_size=16, in_chans=3, embed_dim=768):
        super().__init__()
        self.img_size = img_size
        self.patch_size = patch_size
        self.num_patches = (img_size // patch_size) ** 2
        self.proj = nn.Conv2d(
            in_chans,
            embed_dim,
            kernel_size=patch_size,
            stride=patch_size,
        )

    def forward(self, x):
        return self.proj(x).flatten(2).transpose(1, 2)


class VisionTransformer(nn.Module):
    def __init__(
        self,
        img_size=(224,),
        patch_size=16,
        in_chans=3,
        num_classes=0,
        embed_dim=768,
        depth=12,
        num_heads=12,
        mlp_ratio=4.0,
        qkv_bias=False,
        qk_scale=None,
        drop_rate=0.0,
        attn_drop_rate=0.0,
        drop_path_rate=0.0,
        norm_layer=nn.LayerNorm,
        **kwargs,
    ):
        super().__init__()
        self.num_features = self.embed_dim = embed_dim
        self.patch_embed = PatchEmbed(
            img_size=img_size[0],
            patch_size=patch_size,
            in_chans=in_chans,
            embed_dim=embed_dim,
        )
        # The first slot is kept for compatibility with DINO/MAE checkpoints.
        self.pos_embed = nn.Parameter(
            torch.zeros(1, self.patch_embed.num_patches + 1, embed_dim)
        )
        drop_rates = torch.linspace(0, drop_path_rate, depth).tolist()
        self.blocks = nn.ModuleList(
            [
                Block(
                    dim=embed_dim,
                    num_heads=num_heads,
                    mlp_ratio=mlp_ratio,
                    qkv_bias=qkv_bias,
                    qk_scale=qk_scale,
                    drop=drop_rate,
                    attn_drop=attn_drop_rate,
                    drop_path_rate=drop_rates[index],
                    norm_layer=norm_layer,
                )
                for index in range(depth)
            ]
        )
        self.norm = norm_layer(embed_dim)
        self.head = (
            nn.Linear(embed_dim, num_classes) if num_classes > 0 else nn.Identity()
        )
        trunc_normal_(self.pos_embed, std=0.02)
        self.apply(self._init_weights)

    @staticmethod
    def _init_weights(module):
        if isinstance(module, nn.Linear):
            trunc_normal_(module.weight, std=0.02)
            if module.bias is not None:
                nn.init.constant_(module.bias, 0)
        elif isinstance(module, nn.LayerNorm):
            nn.init.constant_(module.bias, 0)
            nn.init.constant_(module.weight, 1.0)

    def interpolate_pos_encoding_without_cls(self, x, width, height):
        source_patches = self.pos_embed.shape[1] - 1
        patch_position = self.pos_embed[:, 1:]
        dim = x.shape[-1]
        width_grid = width // self.patch_embed.patch_size + 0.1
        height_grid = height // self.patch_embed.patch_size + 0.1
        source_grid = math.sqrt(source_patches)
        patch_position = nn.functional.interpolate(
            patch_position.reshape(
                1,
                int(source_grid),
                int(source_grid),
                dim,
            ).permute(0, 3, 1, 2),
            scale_factor=(width_grid / source_grid, height_grid / source_grid),
            mode="bicubic",
        )
        if (
            int(width_grid) != patch_position.shape[-2]
            or int(height_grid) != patch_position.shape[-1]
        ):
            raise RuntimeError("positional embedding interpolation has invalid shape")
        return patch_position.permute(0, 2, 3, 1).view(1, -1, dim)

    def forward_mae(self, x, mask=None, mae_mask=None):
        batch, _, width, height = x.shape
        x = self.patch_embed(x)
        x = x + self.interpolate_pos_encoding_without_cls(x, width, height)
        _, _, channels = x.shape
        visible = x[~mae_mask].reshape(batch, -1, channels)
        for block in self.blocks:
            visible = block(visible, mask)
        return self.norm(visible)


def vit_base(patch_size=16, **kwargs):
    return VisionTransformer(
        patch_size=patch_size,
        embed_dim=768,
        depth=12,
        num_heads=12,
        mlp_ratio=4,
        qkv_bias=True,
        norm_layer=partial(nn.LayerNorm, eps=1e-6),
        **kwargs,
    )


class DinoCluster(nn.Module):
    """Four scale-specific projection heads trained with PGCL."""

    def __init__(self, backbone, feats_len=128):
        super().__init__()
        self.dino_model = backbone
        self.bce = nn.BCEWithLogitsLoss()
        self.out_linear_0 = nn.Linear(768, feats_len)
        self.out_linear_1 = nn.Linear(768, feats_len)
        self.out_linear_2 = nn.Linear(768, feats_len)
        self.out_linear_3 = nn.Linear(768, feats_len)

    def forward_features(self, x):
        """Return all-token features from the four PGM projection heads."""
        batch, _, height, width = x.shape
        patch_size = self.dino_model.patch_embed.patch_size
        token_count = (height // patch_size) * (width // patch_size)
        mae_mask = torch.zeros(
            (batch, token_count),
            dtype=torch.bool,
            device=x.device,
        )
        features = self.dino_model.forward_mae(x, mae_mask=mae_mask)
        return (
            self.out_linear_0(features),
            self.out_linear_1(features),
            self.out_linear_2(features),
            self.out_linear_3(features),
        )

    def forward(
        self,
        x,
        index,
        mask,
        scale_index,
        mae_mask,
    ):
        features = self.dino_model.forward_mae(x, mae_mask=mae_mask)
        projected = [
            self.out_linear_0(features),
            self.out_linear_1(features),
            self.out_linear_2(features),
            self.out_linear_3(features),
        ]
        similarities = torch.stack(
            [self._get_similarity(head_features, index) for head_features in projected],
            dim=2,
        )
        return self._cal_loss(similarities, mask, scale_index)

    @staticmethod
    def _get_similarity(features, index):
        feature_dim = features.shape[2]
        gather_index = index.unsqueeze(2).expand(-1, -1, feature_dim)
        anchors = features.gather(1, gather_index)
        features = nn.functional.normalize(features, dim=2)
        anchors = nn.functional.normalize(anchors, dim=2)
        cosine_similarity = torch.matmul(anchors, features.transpose(1, 2))
        return (cosine_similarity - 0.5) * 10.0

    def _cal_loss(
        self,
        predictions,
        targets,
        scale_index,
    ):
        batch, anchor_count, head_count, visible_tokens = predictions.shape
        predictions = predictions.view(
            batch * anchor_count,
            head_count,
            visible_tokens,
        )
        targets = targets.view(batch * anchor_count, 1, visible_tokens)
        gather_index = scale_index.view(-1, 1, 1).expand(-1, 1, visible_tokens)
        predictions = predictions.gather(1, gather_index.detach())
        return self.bce(predictions, targets)
