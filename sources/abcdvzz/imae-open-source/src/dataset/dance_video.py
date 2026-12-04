import json
import random
from typing import List

import numpy as np
import pandas as pd
import torch
import torchvision.transforms as transforms
from decord import VideoReader
from PIL import Image
from torch.utils.data import Dataset
from transformers import CLIPImageProcessor

import pickle
import torch.nn.functional as F

class HumanDanceVideoDataset(Dataset):
    def __init__(
        self,
        sample_rate,
        n_sample_frames,
        width,
        height,
        img_scale=(1.0, 1.0),
        img_ratio=(0.9, 1.0),
        drop_ratio=0.1,
        data_meta_paths=["./data/fashion_meta.json"],
        mean_std_file="./talkshow_mean_std.npy",
    ):
        super().__init__()
        self.sample_rate = sample_rate
        self.n_sample_frames = n_sample_frames
        self.width = width
        self.height = height
        self.img_scale = img_scale
        self.img_ratio = img_ratio

        vid_meta = []
        for data_meta_path in data_meta_paths:
            vid_meta.extend(json.load(open(data_meta_path, "r")))
        self.vid_meta = vid_meta

        self.clip_image_processor = CLIPImageProcessor()

        self.pixel_transform = transforms.Compose(
            [
                transforms.Resize(
                    (height, width),
                ),
                transforms.ToTensor(),
                transforms.Normalize([0.5], [0.5]),
            ]
        )

        self.cond_transform = transforms.Compose(
            [
                transforms.Resize(
                    (height, width),
                ),
                transforms.ToTensor(),
            ]
        )

        self.drop_ratio = drop_ratio

        print(mean_std_file)
        mean_std_dict = np.load(mean_std_file, allow_pickle=True)[()]
        self.pose_mean = self.extract_pose(torch.from_numpy(mean_std_dict["pose_mean"]).float())        
        self.pose_std = self.extract_pose(torch.from_numpy(mean_std_dict["pose_std"]).float())
        self.expression_mean = torch.cat([torch.from_numpy(mean_std_dict["pose_mean"][:3]).float(), torch.from_numpy(mean_std_dict["expression_mean"]).float()], dim=-1)
        self.expression_std = torch.cat([torch.from_numpy(mean_std_dict["pose_mean"][:3]).float(), torch.from_numpy(mean_std_dict["expression_std"]).float()], dim=-1)

        self.motion_mean = torch.cat([self.pose_mean, self.expression_mean], dim=-1)
        self.motion_std = torch.cat([self.pose_std, self.expression_std], dim=-1)

    def augmentation(self, images, transform, state=None):
        if state is not None:
            torch.set_rng_state(state)
        if isinstance(images, List):
            transformed_images = [transform(img) for img in images]
            ret_tensor = torch.stack(transformed_images, dim=0)  # (f, c, h, w)
        else:
            ret_tensor = transform(images)  # (c, h, w)
        return ret_tensor

    def __getitem__(self, index):
        video_meta = self.vid_meta[index]
        video_path = video_meta["video_path"]

        video_reader = VideoReader(video_path)

        video_length = len(video_reader)
        if video_length > 3000:
            video_length = 3000

        ##################
        clip_length = min(video_length, 80)
        start_idx = random.randint(0, video_length - clip_length)
        batch_index_pose = np.linspace(start_idx, start_idx + clip_length - 1, 80, dtype=int).tolist()

        start_idx = random.randint(batch_index_pose[0], batch_index_pose[-1]-64)
        batch_index = np.linspace(start_idx, start_idx + 64 - 1, self.n_sample_frames, dtype=int).tolist()
        batch_index_up = np.linspace(batch_index[0], batch_index[-1], len(batch_index), dtype=int).tolist()

        indices = []
        for element in batch_index:
                indices.append(batch_index_pose.index(element))
        indices = torch.tensor(indices)

        # read frames and kps
        vid_pil_image_list = []
        for index in batch_index:
            img = video_reader[index]
            vid_pil_image_list.append(Image.fromarray(img.asnumpy()))

        ref_img_idx = batch_index[0]

        ref_img = Image.fromarray(video_reader[ref_img_idx].asnumpy())

        # transform
        state = torch.get_rng_state()
        pixel_values_vid = self.augmentation(
            vid_pil_image_list, self.pixel_transform, state
        )

        pixel_values_ref_img = self.augmentation(ref_img, self.pixel_transform, state)
        clip_ref_img = self.clip_image_processor(
            images=ref_img, return_tensors="pt"
        ).pixel_values[0]

        a = open(video_meta["pkl_path"],'rb+')
        sample = pickle.load(a)
        pose, expression, aud_raw, mfcc, mel, speaker, aud_file, betas = sample
        pose = torch.from_numpy(pose.copy()).float()
        expression = torch.from_numpy(expression.copy()).float()
        aud_raw = torch.from_numpy(aud_raw.copy()).float()
        mfcc = torch.from_numpy(mfcc.copy()).float() 
        mel = torch.from_numpy(mel.copy()).float()
        speaker = torch.from_numpy(speaker.copy()).float() 
        betas = torch.from_numpy(betas.copy()).float() 

        jaw_pose, leye_pose, reye_pose, global_orient, body_pose, hand_pose = torch.split(pose, [3,3,3,3, 63, 90], dim=-1)
        low1, up1, low2, up2, low3, up3, low4, up4 = torch.split(body_pose, [6, 3, 6, 3, 6, 3, 6, 30], dim=-1)
        pose = torch.cat([up1, up2, up3, up4, hand_pose], dim=-1)
        expression = torch.cat([jaw_pose, expression], dim=-1)

        pose = self.standardize(pose, self.pose_mean, self.pose_std)
        expression = self.standardize(expression, self.expression_mean, self.expression_std)

        b = open(video_meta["hubert_path"],'rb+')
        hubert = pickle.load(b)
        hubert = torch.from_numpy(hubert.copy()).float() 
        hubert = F.interpolate(hubert.swapaxes(-1,-2).unsqueeze(0), size=mel.shape[0], mode='linear', align_corners=True).swapaxes(-1,-2).squeeze()

        poses_list = []
        expression_list = []
        aud_feat_list = []
        pretrain_aud_feat_list = []
        
        if pose.shape[0]<video_length or mel.shape[0]<video_length :
            print(pose.shape[0])
            print(mel.shape[0])
            print(video_length)
            print(video_path)
            return clip_ref_img
    
        for tgt_img_idx in batch_index_pose:
            poses_list.append(pose[tgt_img_idx])
            expression_list.append(expression[tgt_img_idx])
            aud_feat_list.append(mel[tgt_img_idx])
            pretrain_aud_feat_list.append(hubert[tgt_img_idx])

        audio_motion= {'poses': torch.stack(poses_list, dim=0) ,
                    'expression': torch.stack(expression_list, dim=0) ,
                    'aud_feat': torch.stack(aud_feat_list, dim=0) ,
                    'pretrain_aud_feat': torch.stack(pretrain_aud_feat_list, dim=0) ,
                    'speaker': speaker,
                    'aud_file': aud_file,
                    'betas': betas
                    }

        sample = dict(
            video_dir=video_path,
            pixel_values_vid=pixel_values_vid,
            pixel_values_ref_img=pixel_values_ref_img,
            clip_ref_img=clip_ref_img,
            audio_motion = audio_motion,
            indices = indices
        )

        return sample

    def __len__(self):
        return len(self.vid_meta)

    def extract_pose(self, pose):
        jaw_pose, leye_pose, reye_pose, global_orient, body_pose, hand_pose = torch.split(pose, [3,3,3,3, 63, 90], dim=-1)
        low1, up1, low2, up2, low3, up3, low4, up4 = torch.split(body_pose, [6, 3, 6, 3, 6, 3, 6, 30], dim=-1)
        pose = torch.cat([up1, up2, up3, up4, hand_pose], dim=-1)
        return pose
    
    def standardize(self, data, mean, std):

        scaled = (data - mean) / std
        return scaled

    def inv_standardize(self, data, mean, std):
        try:
            inv_scaled = data * std + mean
        except:
            inv_scaled = data * std.numpy() + mean.numpy()
        return inv_scaled
        
if __name__ == "__main__":
    train_dataset = HumanDanceVideoDataset(
        width=512,
        height=512,
        n_sample_frames=16,
        sample_rate=1,
        img_scale=(1.0, 1.0),
        data_meta_paths=[''],
    )
    train_dataloader = torch.utils.data.DataLoader(
        train_dataset, batch_size=1, shuffle=True, num_workers=0
    )
    from tqdm import tqdm
    for i in tqdm(train_dataloader):
        continue