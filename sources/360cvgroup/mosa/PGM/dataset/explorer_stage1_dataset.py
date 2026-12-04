"""Video-only PGM dataset adapted from the Explorer implementation."""

import glob
import os
import random

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset
from torchvision import ops, transforms

import utils.data_io as io
import utils.data_process as process


class ExplorerDataset(Dataset):
    """Builds PGCL supervision from MGMS-generated video pseudo-masks."""

    def __init__(
        self,
        video_path_dict,
        aug_params,
        mask_ratio=0.75,
        max_retries=100,
    ):
        self.video_info = self._load_video_data(video_path_dict)
        if not self.video_info:
            raise ValueError("the video pseudo-label pool must be non-empty")
        self.transform = self._init_transforms()
        self.aug_params = aug_params
        self.mask_ratio = mask_ratio
        self.max_retries = max_retries

    def __len__(self):
        return len(self.video_info)

    def __getitem__(self, index):
        last_error = None
        attempt_count = min(self.max_retries, len(self.video_info))
        for offset in range(attempt_count):
            record = self.video_info[(index + offset) % len(self.video_info)]
            try:
                return self._sample(record)
            except (OSError, ValueError, TypeError, IndexError, AttributeError) as error:
                last_error = error
        raise RuntimeError(
            f"failed to construct a PGM sample after {attempt_count} attempts"
        ) from last_error

    def _sample(self, record):
        image_path, mask_path = record
        image, masks = self._load_training_record(
            image_path,
            mask_path,
            center_crop_masks=True,
        )

        masks = self._select_masks(
            masks,
            self.aug_params["temp_select_num"],
        )
        image, masks = self._resize_image_and_masks(
            image,
            masks,
        )
        image, masks = self._copy_and_paste(
            image,
            masks,
        )

        if masks.max() <= self.aug_params["pos_thres"]:
            raise ValueError("no pseudo-mask exceeds the crop threshold")
        crop_points = np.argwhere(masks >= self.aug_params["pos_thres"])
        point = random.choice(crop_points.tolist())[1:]
        image, masks = self._rand_crop_image(
            image,
            masks,
            point,
        )
        if not masks:
            raise ValueError("no pseudo-mask survives the random crop")

        image, masks = self._augmentation(image, masks)
        masks = self._get_index_masks(
            masks,
            self.aug_params["select_num"],
        )
        masks = torch.from_numpy(masks)
        masks = (self._downsize_mask(masks) > 0.5).float()
        if not torch.all(masks.sum(dim=(1, 2)) > 0):
            raise ValueError("a sampled mask has no positive patch after pooling")

        boxes = ops.masks_to_boxes(masks)
        mask_indices = self._get_index(masks)
        anchor_count = masks.shape[0]
        masks = masks.view(anchor_count, -1)
        grid_size = self.aug_params["image_size"][0] // self.aug_params["patch_size"]
        mae_mask = self._get_mae_mask(
            grid_size * grid_size,
            self.mask_ratio,
            mask_indices,
        )
        visible_masks = self._get_masks_selected_vis(masks, mae_mask)
        visible_indices = self._get_feat_idx_vis(mask_indices, mae_mask)
        scale_indices = self._get_scale_index(boxes)
        return (
            image,
            visible_masks,
            visible_indices,
            scale_indices,
            mae_mask,
        )

    def _load_training_record(
        self,
        image_path,
        mask_path,
        center_crop_masks,
    ):
        image = io.load_jpg(image_path)
        image_cv2 = io.load_by_cv2(image_path)
        if image_cv2 is None or image_cv2.shape != image.shape:
            raise ValueError(f"failed to decode image consistently: {image_path}")

        masks = cv2.imread(mask_path, cv2.IMREAD_GRAYSCALE)
        if masks is None:
            raise OSError(f"failed to load masks for {image_path}")
        masks = masks.astype("float32") / 255.0
        mask_height, mask_width = masks.shape
        masks = masks.reshape(mask_height // mask_width, mask_width, mask_width)
        if center_crop_masks:
            masks = self._crop_center_area(masks, image.shape[0], image.shape[1])
        return image, masks

    def _copy_and_paste(self, image, masks):
        if random.random() < 0.1:
            return image, masks

        image_path, mask_path = random.choice(self.video_info)
        source_image, source_masks = self._load_training_record(
            image_path,
            mask_path,
            center_crop_masks=True,
        )

        source_mask = source_masks[random.randint(0, source_masks.shape[0] - 1)]
        height, width = source_image.shape[:2]
        source_mask = process.resize_cv2(source_mask, (width, height), order=1)
        box = self._mask_to_bbox(source_mask)
        mask_patch = process.img_crop(source_mask, bbox_2d=box)
        image_patch = process.img_crop(source_image, bbox_2d=box)

        start = [
            random.randint(0, image.shape[0] - 1),
            random.randint(0, image.shape[1] - 1),
        ]
        pasted_mask = np.zeros_like(masks[0])
        pasted_image = np.zeros_like(image)
        process.img_copy(pasted_mask, mask_patch, start)
        process.img_copy(pasted_image, image_patch, start)
        foreground = pasted_mask > 0.5
        output_image = np.where(foreground[:, :, None], pasted_image, image)
        masks[:, foreground] = 0
        masks = np.concatenate([masks, pasted_mask[None]], axis=0)
        return output_image, masks

    @staticmethod
    def _mask_to_bbox(mask):
        rows = np.any(mask, axis=1)
        cols = np.any(mask, axis=0)
        row_min = np.argmax(rows)
        row_max = mask.shape[0] - 1 - np.argmax(np.flipud(rows))
        col_min = np.argmax(cols)
        col_max = mask.shape[1] - 1 - np.argmax(np.flipud(cols))
        return row_min, col_min, row_max, col_max

    @staticmethod
    def _crop_center_area(masks, image_height, image_width):
        mask_height, mask_width = masks[0].shape
        if image_height > image_width:
            crop_height = mask_height
            crop_width = int(image_width * mask_height / image_height)
        else:
            crop_width = mask_width
            crop_height = int(image_height * mask_width / image_width)
        top = (mask_height - crop_height) // 2
        left = (mask_width - crop_width) // 2
        return np.array(
            [mask[top : top + crop_height, left : left + crop_width] for mask in masks]
        )

    @staticmethod
    def _get_scale_index(boxes):
        # masks_to_boxes returns xyxy coordinates on the 64x64 patch grid.
        scales = torch.sqrt(
            (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        )
        # These are the paper's normalized [1/8, 1/4, 1/2] boundaries on 64 patches.
        return torch.bucketize(
            scales,
            torch.tensor([8.0, 16.0, 32.0]),
            right=True,
        )

    @staticmethod
    def _get_index(masks):
        mask_indices = []
        grid_size = masks.shape[1]
        for mask in masks:
            positives = torch.argwhere(mask > 0)
            y, x = positives[random.randint(0, positives.shape[0] - 1)]
            mask_indices.append((y * grid_size + x).item())
        return mask_indices

    @staticmethod
    def _select_masks(masks, select_num):
        mask_count = masks.shape[0]
        if select_num > mask_count:
            indices = list(range(mask_count))
        else:
            indices = random.sample(list(range(mask_count)), k=select_num)
        return [masks[i] for i in indices]

    def _resize_image_and_masks(self, image, masks):
        if random.random() < self.aug_params["image_crop_ratio"]:
            height, width = image.shape[:2]
            short_size = random.randint(*self.aug_params["image_size_range"])
            if height < width:
                new_height = short_size
                new_width = int(new_height * width / height)
            else:
                new_width = short_size
                new_height = int(new_width * height / width)
            size = (new_width, new_height)
        else:
            size = tuple(self.aug_params["image_size"])

        image = process.resize_cv2(image, size, order=1)
        resized_masks = [process.resize_cv2(mask, size, order=1) for mask in masks]
        return image, np.array(resized_masks)

    @staticmethod
    def _get_feat_idx_vis(feature_indices, mae_mask):
        visible_original_indices = torch.arange(mae_mask.shape[0])[~mae_mask]
        return torch.tensor(
            [
                torch.argwhere(visible_original_indices == index)[0, 0]
                for index in feature_indices
            ]
        )

    @staticmethod
    def _get_mae_mask(num_patches, mask_ratio, selected_indices):
        selected_indices = list(set(selected_indices))
        visible_count = num_patches - int(mask_ratio * num_patches)
        candidates = sorted(set(range(num_patches)) - set(selected_indices))
        sampled = random.sample(candidates, visible_count - len(selected_indices))
        visible_indices = sampled + selected_indices
        mask = torch.ones(num_patches, dtype=torch.bool)
        mask[visible_indices] = False
        return mask

    @staticmethod
    def _get_masks_selected_vis(masks, mae_mask):
        return torch.stack([mask[~mae_mask] for mask in masks])

    def _load_video_data(self, path_dict):
        records = []
        for mask_path in glob.glob(os.path.join(path_dict["mask_dir"], "*.png")):
            name = os.path.basename(mask_path)
            records.append(
                (
                    os.path.join(path_dict["image_dir"], name.replace(".png", ".jpg")),
                    mask_path,
                )
            )
        return records

    @staticmethod
    def _init_transforms():
        return transforms.Compose(
            [
                transforms.ColorJitter(
                    brightness=0.3,
                    contrast=0.3,
                    saturation=0.3,
                    hue=0.05,
                ),
                transforms.ToTensor(),
                transforms.Normalize(
                    (0.485, 0.456, 0.406),
                    (0.229, 0.224, 0.225),
                ),
            ]
        )

    def _rand_crop_image(self, image, masks, point):
        crop_height, crop_width = self.aug_params["image_size"]
        if image.shape[:2] == (crop_height, crop_width):
            keep = [
                index
                for index, mask in enumerate(masks)
                if np.max(mask) >= self.aug_params["pos_thres"]
            ]
            return image, [masks[i] for i in keep]

        position = [
            point[0] * image.shape[0] / masks[0].shape[0],
            point[1] * image.shape[1] / masks[0].shape[1],
        ]
        top = position[0] - crop_height // 2
        left = position[1] - crop_width // 2
        bottom, right = top + crop_height, left + crop_width
        image = process.img_crop(image, (top, left), (bottom, right))
        output_masks = []
        for mask in masks:
            cropped_mask = process.img_crop(mask, (top, left), (bottom, right))
            if np.max(cropped_mask) >= self.aug_params["pos_thres"]:
                output_masks.append(cropped_mask)
        return image, output_masks

    def _augmentation(self, image, masks):
        if random.random() > 0.5:
            image = image[:, ::-1]
            masks = [mask[:, ::-1] for mask in masks]
        return self.transform(process.opencv2pil(image)), masks

    @staticmethod
    def _get_index_masks(masks, select_num):
        if len(masks) >= select_num:
            selected = random.sample(list(range(len(masks))), k=select_num)
        else:
            selected = list(range(len(masks)))
            selected.extend(
                random.choice(list(range(len(masks))))
                for _ in range(select_num - len(masks))
            )
        return np.array([masks[i] for i in selected], dtype="float32")

    def _downsize_mask(self, masks):
        patch_size = self.aug_params["patch_size"]
        return torch.nn.functional.avg_pool2d(
            masks.unsqueeze(0),
            kernel_size=patch_size,
            stride=patch_size,
        )[0]
