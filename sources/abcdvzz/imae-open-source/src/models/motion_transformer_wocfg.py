
from cv2 import norm
import torch
import torch.nn.functional as F
from torch import layer_norm, nn
import numpy as np

import math
import time
import os
import pickle
from torch.nn.utils import weight_norm

# Periodic Positional Encoding
class PeriodicPositionalEncoding(nn.Module):
    def __init__(self, d_model, dropout=0.1, period=25, max_seq_len=600):
        super(PeriodicPositionalEncoding, self).__init__()
        self.dropout = nn.Dropout(p=dropout)
        pe = torch.zeros(period, d_model)
        position = torch.arange(0, period, dtype=torch.float16).unsqueeze(1)

        div_term = torch.exp(torch.arange(0, d_model, 2).float() * (-math.log(10000.0) / d_model))
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0) # (1, period, d_model)
        repeat_num = (max_seq_len//period) + 1 # 1 if max_seq_len % period == 0 else 0
        pe = pe.repeat(1, repeat_num, 1)
        self.register_buffer('pe', pe)

    def forward(self, x, dropout=False):

        x = x + self.pe[:, :x.size(1), :]
        
        if dropout:
            x = self.dropout(x)
        return x


def timestep_embedding(timesteps, dim, max_period=10000):
    """
    Create sinusoidal timestep embeddings.
    :param timesteps: a 1-D Tensor of N indices, one per batch element.
                      These may be fractional.
    :param dim: the dimension of the output.
    :param max_period: controls the minimum frequency of the embeddings.
    :return: an [N x dim] Tensor of positional embeddings.
    """
    half = dim // 2
    freqs = torch.exp(
        -math.log(max_period) * torch.arange(start=0, end=half, dtype=torch.float) / half
    ).to(device=timesteps.device)
    args = timesteps[:, None].float() * freqs[None]
    embedding = torch.cat([torch.cos(args), torch.sin(args)], dim=-1)
    if dim % 2:
        embedding = torch.cat([embedding, torch.zeros_like(embedding[:, :1])], dim=-1)
    return embedding


def zero_module(module):
    """
    Zero out the parameters of a module and return it.
    """
    for p in module.parameters():
        p.detach().zero_()
    return module


class StylizationBlock(nn.Module):

    def __init__(self, latent_dim, time_embed_dim, dropout):
        super().__init__()
        self.emb_layers = nn.Sequential(
            nn.SiLU(),
            nn.Linear(time_embed_dim, 2 * latent_dim),
        )
        self.norm = nn.LayerNorm(latent_dim)
        self.out_layers = nn.Sequential(
            nn.SiLU(),
            nn.Dropout(p=dropout),
            zero_module(nn.Linear(latent_dim, latent_dim)),
        )

    def forward(self, h, emb):
        """
        h: B, T, D
        emb: B, D
        """
        # B, 1, 2D
        emb_out = self.emb_layers(emb).unsqueeze(1)

        # scale: B, 1, D / shift: B, 1, D
        scale, shift = torch.chunk(emb_out, 2, dim=2)
        h = self.norm(h) * (1 + scale) + shift

        h = self.norm(h)

        h = self.out_layers(h)

        return h


class LinearTemporalSelfAttention(nn.Module):

    def __init__(self, seq_len, latent_dim, num_head, dropout, time_embed_dim):
        super().__init__()
        self.num_head = num_head
        self.norm = nn.LayerNorm(latent_dim)
        self.query = nn.Linear(latent_dim, latent_dim)
        self.key = nn.Linear(latent_dim, latent_dim)
        self.value = nn.Linear(latent_dim, latent_dim)
        self.dropout = nn.Dropout(dropout)
        self.proj_out = StylizationBlock(latent_dim, time_embed_dim, dropout)
    
    def forward(self, x, emb, src_mask):
        """
        x: B, T, D
        """
        B, T, D = x.shape
        H = self.num_head
        # B, T, D
        query = self.query(self.norm(x))
        # B, T, D
        key = (self.key(self.norm(x)) + (1 - src_mask) * -1000000)
        query = F.softmax(query.view(B, T, H, -1), dim=-1)
        key = F.softmax(key.view(B, T, H, -1), dim=1)
        # B, T, H, HD
        value = (self.value(self.norm(x)) * src_mask).view(B, T, H, -1)
        # B, H, HD, HD
        attention = torch.einsum('bnhd,bnhl->bhdl', key, value)
        y = torch.einsum('bnhd,bhdl->bnhl', query, attention).reshape(B, T, D)
        y = x + self.proj_out(y, emb)
        return y


class FFN(nn.Module):

    def __init__(self, latent_dim, ffn_dim, dropout, time_embed_dim):
        super().__init__()
        self.linear1 = nn.Linear(latent_dim, ffn_dim)
        self.linear2 = zero_module(nn.Linear(ffn_dim, latent_dim))
        self.activation = nn.GELU()
        self.dropout = nn.Dropout(dropout)
        self.proj_out = StylizationBlock(latent_dim, time_embed_dim, dropout)

        self.norm = nn.LayerNorm(latent_dim)

    def forward(self, x, emb):
        x = self.norm(x)

        y = self.linear2(self.dropout(self.activation(self.linear1(x))))

        y = x + self.proj_out(y, emb)

        return y


class LinearTemporalDiffusionTransformerLayer_aud(nn.Module):
    def __init__(self,
                 seq_len=60,
                 latent_dim=32,
                 aud_latent_dim=512,
                 time_embed_dim=128,
                 ffn_dim=256,
                 num_head=4,
                 dropout=0.1,
                 cond_proj=True):
        super().__init__()

        pre_proj_dim = 256        

        if cond_proj:

            self.feat_proj = nn.Sequential(
                nn.LayerNorm(pre_proj_dim),
                nn.Linear(pre_proj_dim, latent_dim*2),
                nn.SiLU(),
                nn.Linear(latent_dim*2, latent_dim),
            )

        self.sa_block = LinearTemporalSelfAttention(
            seq_len, latent_dim, num_head, dropout, time_embed_dim)

        self.ffn = FFN(latent_dim, ffn_dim, dropout, time_embed_dim)

    def forward(self, x, xf, emb, src_mask, add_cond={}, null_cond_emb=None):

        x_ori = x
        if add_cond in [{}, None] and xf != None:
            x = torch.cat((x, xf), -1)
        elif add_cond not in [{}, None] and xf != None:
            print('asadffdsfafaf\n')
            try:
                x = torch.cat((x, xf, add_cond), -1)
            except:
                import pdb; pdb.set_trace()

        if xf != None:
            x = self.feat_proj(x)

        x = x + x_ori

        x = self.sa_block(x, emb, src_mask) 

        x = self.ffn(x, emb)

        return x


class LinearTemporalDiffusionTransformerLayer_exp(nn.Module):
    def __init__(self,
                #  opt,
                 seq_len=60,
                 latent_dim=32,
                 aud_latent_dim=512,
                 time_embed_dim=128,
                 ffn_dim=256,
                 num_head=4,
                 dropout=0.1,
                 cond_proj=True):
        super().__init__()

        pre_proj_dim = 896     # 512 256 128  

        if cond_proj:

            self.feat_proj = nn.Sequential(
                nn.LayerNorm(pre_proj_dim),
                nn.Linear(pre_proj_dim, latent_dim*2),
                nn.SiLU(),
                nn.Linear(latent_dim*2, latent_dim),
            )

        self.sa_block = LinearTemporalSelfAttention(
            seq_len, latent_dim, num_head, dropout, time_embed_dim)

        self.ffn = FFN(latent_dim, ffn_dim, dropout, time_embed_dim)

    def forward(self, x, xf, emb, src_mask, add_cond={}, null_cond_emb=None):

        x_ori = x

        if add_cond in [{}, None] and xf != None:
            x = torch.cat((x, xf), -1)
        elif add_cond not in [{}, None] and xf != None:
            try:
                x = torch.cat((x, xf, add_cond), -1)
            except:
                import pdb; pdb.set_trace()

        if xf != None:
            x = self.feat_proj(x)
        
        x = x + x_ori

        x = self.sa_block(x, emb, src_mask) 

        x = self.ffn(x, emb)

        return x


class LinearTemporalDiffusionTransformerLayer_ges(nn.Module):
    def __init__(self,
                 seq_len=60,
                 latent_dim=32,
                 aud_latent_dim=512,
                 time_embed_dim=128,
                 ffn_dim=256,
                 num_head=4,
                 dropout=0.1,
                 cond_proj=True):
        super().__init__()

        pre_proj_dim = 999        # 512 256 128 103

        if cond_proj:

            self.feat_proj = nn.Sequential(
                nn.LayerNorm(pre_proj_dim),
                nn.Linear(pre_proj_dim, latent_dim*2),
                nn.SiLU(),
                nn.Linear(latent_dim*2, latent_dim),
            )

        self.sa_block = LinearTemporalSelfAttention(
            seq_len, latent_dim, num_head, dropout, time_embed_dim)

        self.ffn = FFN(latent_dim, ffn_dim, dropout, time_embed_dim)

    def forward(self, x, xf, emb, src_mask, add_cond={}, null_cond_emb=None):

        x_ori = x

        if add_cond in [{}, None] and xf != None:
            x = torch.cat((x, xf), -1)
        elif add_cond not in [{}, None] and xf != None:
            try:
                x = torch.cat((x, xf, add_cond), -1)
            except:
                import pdb; pdb.set_trace()

        if xf != None:
            x = self.feat_proj(x)

        x = x + x_ori

        x = self.sa_block(x, emb, src_mask) 

        x = self.ffn(x, emb)

        return x


class MotionTransformer_exp(nn.Module):
    def __init__(self,
                 input_feats,
                 audio_dim = 128,
                 style_dim = 4,
                 num_frames=240,
                 latent_dim=512,
                 ff_size=1024,
                 num_layers=8,
                 num_heads=8,
                 dropout=0,
                 activation="gelu", 
                 num_text_layers=4,
                 aud_latent_dim=256,
                 text_ff_size=2048,
                 text_num_heads=4,
                 no_clip=False,
                 pe_type='learnable',
                 block = None,
                 expCondition_gesture_only=None,
                 expression_only=False,
                 **kargs):
        super().__init__()
        
        self.num_frames = num_frames
        self.latent_dim = latent_dim
        self.ff_size = ff_size
        self.num_layers = num_layers
        self.num_heads = num_heads
        self.dropout = dropout
        self.activation = activation  
        self.input_feats = input_feats
        self.time_embed_dim = latent_dim * 4

        self.audio_dim = audio_dim

        if pe_type == 'learnable':
            self.sequence_embedding = nn.Parameter(torch.randn(num_frames, latent_dim))
        elif pe_type == 'ppe_sinu':
            self.PPE = PeriodicPositionalEncoding(latent_dim, period = 25)
        elif pe_type == 'pe_sinu':
            self.PE = PeriodicPositionalEncoding(latent_dim, period = 600)
        elif pe_type == 'ppe_sinu_dropout':
            self.PPE_drop = PeriodicPositionalEncoding(latent_dim, period = 25)
        elif pe_type == 'pe_sinu_repeat':
            self.PE = PeriodicPositionalEncoding(latent_dim, period = 200)
        
        # compute dimension of the condition
        self.pre_proj_dim = latent_dim
        self.pre_proj_dim = self.pre_proj_dim + aud_latent_dim
        self.pre_proj_dim += 128
                
        # Input Embedding
        self.joint_embed = nn.Linear(self.input_feats, latent_dim)

        self.audio_proj = nn.Linear(audio_dim, aud_latent_dim)
        self.norm = nn.LayerNorm(audio_dim)

        self.hubert_encoder = nn.Sequential(*[
            nn.Conv1d(1024, 128, 3, 1, 1, bias=False),
            nn.BatchNorm1d(128),
            nn.GELU(),
            nn.Conv1d(128, 128, 3, 1, 1, bias=False)
        ])

        self.time_embed = nn.Sequential(
            nn.Linear(latent_dim, self.time_embed_dim),
            nn.SiLU(),
            nn.Linear(self.time_embed_dim, self.time_embed_dim),
        )

        self.pid_embed = nn.Sequential(
            nn.Linear(style_dim, self.time_embed_dim),
            nn.SiLU(),
            nn.Linear(self.time_embed_dim, self.time_embed_dim),
        )

        self.temporal_decoder_blocks = nn.ModuleList()

        for i in range(num_layers):
            self.temporal_decoder_blocks.append(
                LinearTemporalDiffusionTransformerLayer_exp(
                    seq_len=num_frames,
                    latent_dim=latent_dim,
                    aud_latent_dim=aud_latent_dim,
                    time_embed_dim=self.time_embed_dim,
                    ffn_dim=ff_size,
                    num_head=num_heads,
                    dropout=dropout
                )
            )
        
        self.out = nn.Linear(latent_dim, self.input_feats)
        
    def generate_src_mask(self, T, length, causal=False):
        B = len(length)
        src_mask = torch.ones(B, T)
        for i in range(B):
            for j in range(length[i], T):
                src_mask[i, j] = 0
        
        if causal:
            for i in range(B):
                for j in range(i+1, length[i]):
                    src_mask[i, j] = 0

        return src_mask
    
    def forward(self, x, timesteps, audio_emb, length, person_id, add_cond={}, pe_type="learnable", y=None, block=None):
        """
        x: B, T, D
        """

        if len(person_id.shape) == 1:
            person_id = person_id.unsqueeze(0)
        
        exp_cond = None
        
        # encode hubert
        add_cond_new = add_cond.copy()

        add_cond_new["pretrain_aud_feat"] = self.hubert_encoder(add_cond["pretrain_aud_feat"].transpose(-1,-2)).transpose(-1,-2)
        
        if add_cond_new in [{}, None]:
            add_cond_new = exp_cond
        else:
            add_cond_new = torch.cat([v for v in add_cond_new.values()], dim=-1)
            if exp_cond != None:
                add_cond_new = torch.cat((add_cond_new, exp_cond), dim=-1)

        emb = self.time_embed(timestep_embedding(timesteps, self.latent_dim)) + self.pid_embed(person_id)
            
        B, T = x.shape[0], x.shape[1]
        length = torch.LongTensor([T for ii in range(B)]).to(x.device)

        # B, T, latent_dim
        h = self.joint_embed(x)
        
        # add positional embedding to gesture seq
        if pe_type == 'learnable':
            h = h + self.sequence_embedding.unsqueeze(0)[:, :T, :]
        elif pe_type == 'ppe_sinu':
            h = self.PPE(h)
        elif pe_type == 'pe_sinu' or pe_type == 'pe_sinu_repeat':
            h = self.PE(h)
        elif pe_type == 'ppe_sinu_dropout':
            h = self.PPE_drop(h, dropout=True)
        
        audio_emb = self.norm(audio_emb)
        audio_emb = self.audio_proj(audio_emb)
        
        src_mask = self.generate_src_mask(T, length).to(x.device).unsqueeze(-1)

        final_h = None
        for module in self.temporal_decoder_blocks:
            h = module(h, audio_emb, emb, src_mask, add_cond=add_cond_new)
            final_h = h

        output = self.out(h).view(B, T, -1).contiguous()

        return output, final_h


class MotionTransformer_ges(nn.Module):
    def __init__(self,
                 input_feats,
                 audio_dim = 128,
                 style_dim = 4,
                 num_frames=240,
                 latent_dim=512,
                 ff_size=1024,
                 num_layers=8,
                 num_heads=8,
                 dropout=0,
                 activation="gelu", 
                 num_text_layers=4,
                 aud_latent_dim=256,
                 text_ff_size=2048,
                 text_num_heads=4,
                 no_clip=False,
                 pe_type='learnable',
                 block = None,
                 expCondition_gesture_only=None,
                 expression_only=False,
                 **kargs):
        super().__init__()
        
        self.num_frames = num_frames
        self.latent_dim = latent_dim
        self.ff_size = ff_size
        self.num_layers = num_layers
        self.num_heads = num_heads
        self.dropout = dropout
        self.activation = activation  
        self.input_feats = input_feats
        self.time_embed_dim = latent_dim * 4

        self.audio_dim = audio_dim

        if pe_type == 'learnable':
            self.sequence_embedding = nn.Parameter(torch.randn(num_frames, latent_dim))
        elif pe_type == 'ppe_sinu':
            self.PPE = PeriodicPositionalEncoding(latent_dim, period = 25)
        elif pe_type == 'pe_sinu':
            self.PE = PeriodicPositionalEncoding(latent_dim, period = 600)
        elif pe_type == 'ppe_sinu_dropout':
            self.PPE_drop = PeriodicPositionalEncoding(latent_dim, period = 25)
        elif pe_type == 'pe_sinu_repeat':
            self.PE = PeriodicPositionalEncoding(latent_dim, period = 200)
        
        # compute dimension of the condition
        self.pre_proj_dim = latent_dim
        self.pre_proj_dim = self.pre_proj_dim + aud_latent_dim + 103
        self.pre_proj_dim += 128

        # Input Embedding
        self.joint_embed = nn.Linear(self.input_feats, latent_dim)

        self.audio_proj = nn.Linear(audio_dim, aud_latent_dim)
        self.norm = nn.LayerNorm(audio_dim)

        self.hubert_encoder = nn.Sequential(*[
            nn.Conv1d(1024, 128, 3, 1, 1, bias=False),
            nn.BatchNorm1d(128),
            nn.GELU(),
            nn.Conv1d(128, 128, 3, 1, 1, bias=False)
        ])

        self.time_embed = nn.Sequential(
            nn.Linear(latent_dim, self.time_embed_dim),
            nn.SiLU(),
            nn.Linear(self.time_embed_dim, self.time_embed_dim),
        )

        self.pid_embed = nn.Sequential(
            nn.Linear(style_dim, self.time_embed_dim),
            nn.SiLU(),
            nn.Linear(self.time_embed_dim, self.time_embed_dim),
        )

        self.temporal_decoder_blocks = nn.ModuleList()

        for i in range(num_layers):
            self.temporal_decoder_blocks.append(
                LinearTemporalDiffusionTransformerLayer_ges(
                    seq_len=num_frames,
                    latent_dim=latent_dim,
                    aud_latent_dim=aud_latent_dim,
                    time_embed_dim=self.time_embed_dim,
                    ffn_dim=ff_size,
                    num_head=num_heads,
                    dropout=dropout
                )
            )
        
        self.out = nn.Linear(latent_dim, self.input_feats)
        
    def generate_src_mask(self, T, length, causal=False):
        B = len(length)
        src_mask = torch.ones(B, T)
        for i in range(B):
            for j in range(length[i], T):
                src_mask[i, j] = 0
        
        if causal:
            for i in range(B):
                for j in range(i+1, length[i]):
                    src_mask[i, j] = 0

        return src_mask
    
    def forward(self, x, timesteps, audio_emb, length, person_id, add_cond={}, pe_type="learnable", y=None, block=None):
        """
        x: B, T, D
        """

        if len(person_id.shape) == 1:
            person_id = person_id.unsqueeze(0)

        audio_emb, exp_cond = torch.split(audio_emb, [self.audio_dim, 103], dim=-1)

        add_cond_new = add_cond.copy()

        add_cond_new["pretrain_aud_feat"] = self.hubert_encoder(add_cond["pretrain_aud_feat"].transpose(-1,-2)).transpose(-1,-2)
        
        if add_cond_new in [{}, None]:
            add_cond_new = exp_cond
        else:
            add_cond_new = torch.cat([v for v in add_cond_new.values()], dim=-1)
            if exp_cond != None:
                add_cond_new = torch.cat((add_cond_new, exp_cond), dim=-1)

        emb = self.time_embed(timestep_embedding(timesteps, self.latent_dim)) + self.pid_embed(person_id)
            
        B, T = x.shape[0], x.shape[1]
        length = torch.LongTensor([T for ii in range(B)]).to(x.device)

        # B, T, latent_dim
        h = self.joint_embed(x)
        
        # add positional embedding to gesture seq
        if pe_type == 'learnable':
            h = h + self.sequence_embedding.unsqueeze(0)[:, :T, :]
        elif pe_type == 'ppe_sinu':
            h = self.PPE(h)
        elif pe_type == 'pe_sinu' or pe_type == 'pe_sinu_repeat':
            h = self.PE(h)
        elif pe_type == 'ppe_sinu_dropout':
            h = self.PPE_drop(h, dropout=True)
        
        audio_emb = self.norm(audio_emb)
        audio_emb = self.audio_proj(audio_emb)
        src_mask = self.generate_src_mask(T, length).to(x.device).unsqueeze(-1)

        final_h = None
        for module in self.temporal_decoder_blocks:
            h = module(h, audio_emb, emb, src_mask, add_cond=add_cond_new)
            final_h = h

        output = self.out(h).view(B, T, -1).contiguous()

        return output, final_h


class UniDiffuser(nn.Module):
    def __init__(self,
                 input_feats,
                 audio_dim = 128,
                 style_dim = 4,
                 num_frames=240,
                 latent_dim=512,
                 ff_size=1024,
                 num_layers=8,
                 num_heads=8,
                 dropout=0,
                 activation="gelu", 
                 num_text_layers=4,
                 aud_latent_dim=256,
                 text_ff_size=2048,
                 text_num_heads=4,
                 no_clip=False,
                 pe_type='learnable',
                 **kargs):
        super().__init__()
        
        self.num_frames = num_frames
        self.latent_dim = latent_dim
        self.ff_size = ff_size
        self.num_layers = num_layers
        self.num_heads = num_heads
        self.dropout = dropout
        self.activation = activation  
        self.input_feats = input_feats
        self.time_embed_dim = latent_dim * 4

        self.time_embed = nn.Sequential(
            nn.Linear(latent_dim, self.time_embed_dim),
            nn.SiLU(),
            nn.Linear(self.time_embed_dim, self.time_embed_dim),
        )

        self.encoder_aud = LinearTemporalDiffusionTransformerLayer_aud(
                            seq_len=num_frames,
                            latent_dim=audio_dim,
                            aud_latent_dim=0,
                            time_embed_dim=self.time_embed_dim,
                            ffn_dim=ff_size,
                            num_head=num_heads,
                            dropout=dropout,
                            cond_proj=False
                        )

        self.encoder_exp = MotionTransformer_exp(
                    input_feats=103,
                    audio_dim=audio_dim*2,
                    style_dim=style_dim,
                    num_frames=num_frames,
                    num_layers=num_layers,
                    ff_size=ff_size,
                    latent_dim=latent_dim,
                    num_heads=num_heads,
                    dropout=dropout,
                    activation=activation, 
                    num_text_layers=num_text_layers,
                    aud_latent_dim=aud_latent_dim,
                    text_ff_size=text_ff_size,
                    text_num_heads=text_num_heads,
                    no_clip=no_clip,
                    pe_type=pe_type,
                    block="expression",
                    expression_only=True,
                    )

        self.encoder_ges = MotionTransformer_ges(
                        input_feats=129,
                        audio_dim=audio_dim*2,
                        style_dim=style_dim,
                        num_frames=num_frames,
                        num_layers=num_layers,
                        ff_size=ff_size,
                        latent_dim=latent_dim,
                        num_heads=num_heads,
                        dropout=dropout,
                        activation=activation, 
                        num_text_layers=num_text_layers,
                        aud_latent_dim=aud_latent_dim,
                        text_ff_size=text_ff_size,
                        text_num_heads=text_num_heads,
                        no_clip=no_clip,
                        pe_type=pe_type,
                        block="gesture"
                        )
        
    def generate_src_mask(self, T, length, causal=False):
        B = len(length)
        src_mask = torch.ones(B, T)
        for i in range(B):
            for j in range(length[i], T):
                src_mask[i, j] = 0
        
        if causal:
            for i in range(B):
                for j in range(i+1, length[i]):
                    src_mask[i, j] = 0

        return src_mask

    def _predict_xstart_from_eps(self, x_t, t, eps, sqrt_alphas):

        assert x_t.shape == eps.shape
        sqrt_recip_alphas_cumprod_t, sqrt_recipm1_alphas_cumprod_t = sqrt_alphas

        return (
            sqrt_recip_alphas_cumprod_t * x_t
            - sqrt_recipm1_alphas_cumprod_t * eps
        )
    
    def forward(self, x, timesteps, sqrt_alphas, audio_emb, length, person_id, sqrt_alphas_whole, add_cond={}, pe_type="learnable", y=None, step=0):

        emb = self.time_embed(timestep_embedding(timesteps, self.latent_dim))
        B, T = x.shape[0], x.shape[1]
        src_mask = self.generate_src_mask(T, length).to(x.device).unsqueeze(-1)

        audio_feat = self.encoder_aud(audio_emb, None, emb, src_mask, add_cond)

        audio_emb = torch.cat((audio_emb, audio_feat), dim=-1)

        gesture, expression = torch.split(x, 129, dim=-1)
        
        exp_noise_t, final_h_exp = self.encoder_exp(expression, timesteps, audio_emb, length, person_id, add_cond, pe_type, y, block="expression")
        
        expr_cond = self._predict_xstart_from_eps(expression, timesteps, exp_noise_t.detach(), sqrt_alphas)
      
        audio_emb = torch.cat((audio_emb, expr_cond), dim=-1)

        ges_noise_t, final_h_ges = self.encoder_ges(gesture, timesteps, audio_emb, length, person_id, add_cond, pe_type, y, block="gesture")

        out = torch.cat((ges_noise_t, exp_noise_t), dim=-1)

        final_h = torch.cat((final_h_exp, final_h_ges), dim=-1)

        return out, final_h
    