# Copyright 2020 The HuggingFace Datasets Authors and the current dataset script contributor.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from pathlib import Path
import os
import warnings
import pandas as pd

from tqdm import tqdm
import datasets


from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.latent_feature import Latent
from pritti.diffusion.dataset.lvae_latent_builder_config import LVAELatentBuilderConfig
from pritti.preprocessing.feature_storing import FeatureCachePickle

_CITATION = """\
@InProceedings{huggingface:dataset,
title = {A great new dataset},
author={huggingface, Inc.
},
year={2020}
}
"""

_DESCRIPTION = """Apache-2.0 license"""
_HOMEPAGE = ""
_LICENSE = ""


VEGETATION_RANGE_LABELS = {
    "low": 0,
    "medium": 1,
    "high": 2,
}

MAP_ID_TO_RANGE_STR = {id: range_str for range_str, id in VEGETATION_RANGE_LABELS.items()}

"""
# First vegetation then vehicles
MAP_ID_TO_RANGE_STR = {
    0: "low_low",
    1: "low_medium",
    2: "low_high",
    3: "medium_low",
    4: "medium_medium",
    5: "medium_high",
    6: "high_low",
    7: "high_medium",
    8: "high_high",
}
"""
PRITTI_CACHE_ROOT = os.getenv("PRITTI_CACHE_ROOT")


class LVAELatentDataset(datasets.GeneratorBasedBuilder):
    """TODO: Short description of my dataset."""

    VERSION = datasets.Version("1.0.0")

    # This is an example of a dataset with multiple configurations.
    # If you don't want/need to define several sub-sets in your dataset,
    # just remove the BUILDER_CONFIG_CLASS and the BUILDER_CONFIGS attributes.

    # If you need to make complex sub-parts in the datasets with configurable options
    # You can create your own builder configuration class to store attribute, inheriting from datasets.BuilderConfig
    # BUILDER_CONFIG_CLASS = MyBuilderConfig

    # You will be able to load one or the other configurations in the following list with
    # data = datasets.load_dataset('my_dataset', 'default')
    BUILDER_CONFIG_CLASS = LVAELatentBuilderConfig
    BUILDER_CONFIGS = [
        LVAELatentBuilderConfig(
            name="lvae_latent",
            version=VERSION,
            description="This part of my dataset covers a first domain",
            latent_name="lvae_latent",
            lvae_config=LVAEConfig(),
        ),
    ]

    DEFAULT_CONFIG_NAME = (
        "lvae_latent"  # It's not mandatory to have a default configuration. Just use one if it make sense.
    )

    def _info(self):
        # TODO: This method specifies the datasets.DatasetInfo object which contains informations and typings for the dataset

        warnings.warn("Considering standard parameters from LVAEConfig for latent shape!")

        c = self.config.lvae_config.latent_channels
        h, w = self.config.lvae_config.latent_frame

        features = datasets.Features(
            {
                "latent": datasets.Array3D(shape=(c, h, w), dtype="float32"),
                "label": datasets.Value("int64"),
                "sample": datasets.Value("string"),
            }
        )

        return datasets.DatasetInfo(
            description=_DESCRIPTION,
            features=features,
            homepage=_HOMEPAGE,
            license=_LICENSE,
            citation=_CITATION,
        )

    def _split_generators(self, dl_manager):
        # TODO: This method is tasked with downloading/extracting the data and defining the splits depending on the configuration
        # If several configurations are possible (listed in BUILDER_CONFIGS), the configuration selected by the user is in self.config.name

        # dl_manager is a datasets.download.DownloadManager that can be used to download and extract URLS
        # It can accept any type or nested list/dict and will give back the same structure with the url replaced with path to local files.
        # By default the archives will be extracted and a path to a cached folder where they are extracted is returned instead of the archive

        # TODO: sort tokens according to train / val splits

        file_paths = self.config.find_file_paths(Path(dl_manager._data_dir))

        return [
            datasets.SplitGenerator(
                name=datasets.Split.TRAIN,
                # These kwargs will be passed to _generate_examples
                gen_kwargs={
                    "filepath": file_paths,
                    "split": "train",
                },
            ),
        ]

    # method parameters are unpacked from `gen_kwargs` as given in `_split_generators`
    def _generate_examples(self, filepath, split):
        # TODO: This method handles input defined in _split_generators to yield (key, example) tuples from the dataset.
        # The `key` is for legacy reasons (tfds) and is not important in itself, but must be unique for each example.

        feature_cache = FeatureCachePickle()
        csv_path = Path(PRITTI_CACHE_ROOT) / "autoencoder_cache/labels.csv"
        df = pd.read_csv(csv_path)

        for key, file_path in tqdm(enumerate(filepath)):

            latent: Latent = feature_cache.load_computed_feature_from_folder(
                file_path / f"{self.config.latent_name}.gz",
                Latent,
            )

            frame_id: str = file_path.name
            split: str = file_path.parent.name
            sequence: str = file_path.parent.parent.name

            name = f"{sequence}/{split}/{frame_id}"

            matched_row = df[df["sample_path"] == name]

            if not matched_row.empty:
                label = matched_row["label"].values[0]
            else:
                raise Exception("Could not find label for frame {}".format(frame_id))

            yield key, {
                "latent": latent.mu,
                "label": VEGETATION_RANGE_LABELS[label],
                "sample": name,
            }
