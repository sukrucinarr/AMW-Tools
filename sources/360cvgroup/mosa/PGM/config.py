"""Published PGM architecture and augmentation settings."""


AUGMENTATION = {
    "image_crop_ratio": 0.5,
    "image_size_range": [256, 512],
    "image_size": [512, 512],
    "pos_thres": 0.7,
    "temp_select_num": 10,
    "select_num": 6,
    "patch_size": 8,
}

MASK_RATIO = 0.75
PROJECTION_DIM = 128
