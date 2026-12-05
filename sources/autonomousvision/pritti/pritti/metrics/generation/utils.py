import numpy as np

from tqdm import tqdm

from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.image_feature import Image


def get_npz(sample_paths):
    bev_semantic_maps = []
    storing_mechanism = FeatureCachePickle()
    for sample_path in tqdm(sample_paths):

        semantic_map_path = sample_path / "bev_semantic_map.gz"
        semantic_map = storing_mechanism.load_computed_feature_from_folder(semantic_map_path, Image)
        bev_semantic_map = semantic_map.data

        # Check if ALL pixels are white ([255, 255, 255])
        all_white = np.all(bev_semantic_map == 255, axis=-1).all()

        # Check if ANY pixel is black ([0, 0, 0])
        any_black = np.all(bev_semantic_map == 0, axis=-1).any()

        if all_white or any_black:
            continue

        bev_semantic_maps.append(bev_semantic_map)

    bev_semantic_maps = np.stack(bev_semantic_maps)
    return bev_semantic_maps
