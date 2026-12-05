import logging
from pathlib import Path
import random
from typing import Any, Dict, List, Optional, Tuple

import pytorch_lightning as pl
import torch
import torch.utils.data


from pritti.autoencoder.data_augmentation.abstract_augmentation import (
    AbstractAugmentation,
)
from pritti.autoencoder.data_loader.autoencoder_dataset import AutoencoderDataset
from pritti.common.features.utils.feature_collagate import FeatureCollate
from pritti.common.features.utils.types import (
    FeaturesType,
    move_features_type_to_device,
)

logger = logging.getLogger(__name__)

DataModuleNotSetupError = RuntimeError('Data module has not been setup, call "setup()"')


def split_sample_paths(cache_path: Path, feature_names: List[str]) -> Dict[str, List[Path]]:

    sample_path_dict: Dict[str, List[Path]] = {split: [] for split in ["train", "val", "all"]}

    for sequence_path in cache_path.iterdir():
        if not sequence_path.is_dir():
            continue
        for split_path in sequence_path.iterdir():
            for sample_path in split_path.iterdir():
                has_features = [(sample_path / f"{feature_name}.gz").is_file() for feature_name in feature_names]

                if all(has_features):
                    sample_path_dict[split_path.name].append(sample_path)
                    sample_path_dict["all"].append(sample_path)

    return sample_path_dict


def create_dataset(
    sample_paths: List[Path],
    dataset_fraction: float,
    dataset_name: str,
    augmentations: Optional[List[AbstractAugmentation]] = None,
) -> torch.utils.data.Dataset:

    # Sample the desired fraction from the total samples
    num_keep = int(len(sample_paths) * dataset_fraction)
    selected_sample_paths = random.sample(sample_paths, num_keep)
    logger.info(f"Number of samples in {dataset_name} set: {len(selected_sample_paths)}")

    return AutoencoderDataset(sample_paths=selected_sample_paths, augmentations=augmentations)


class AutoencoderDataModule(pl.LightningDataModule):
    """
    Datamodule wrapping all preparation and dataset creation functionality.
    """

    def __init__(
        self,
        cache_path: Path,
        train_fraction: float,
        val_fraction: float,
        # test_fraction: float,
        dataloader_params: Dict[str, Any],
        augmentations: Optional[List[AbstractAugmentation]] = None,
    ) -> None:
        """
        Initialize the class.
        :param feature_preprocessor: Feature preprocessor object.
        :param train_fraction: Fraction of training examples to load.
        :param val_fraction: Fraction of validation examples to load.
        :param test_fraction: Fraction of test examples to load.
        :param dataloader_params: Parameter dictionary passed to the dataloaders.
        :param augmentors: Augmentor object for providing data augmentation to data samples.
        """
        super().__init__()

        assert train_fraction > 0.0, "Train fraction has to be larger than 0!"
        assert val_fraction > 0.0, "Validation fraction has to be larger than 0!"
        # assert test_fraction >= 0.0, "Test fraction has to be larger/equal than 0!"

        self._cache_path = cache_path

        # Datasets
        self._train_set: Optional[torch.utils.data.Dataset] = None
        self._val_set: Optional[torch.utils.data.Dataset] = None
        # self._test_set: Optional[torch.utils.data.Dataset] = None

        # Fractions
        self._train_fraction = train_fraction
        self._val_fraction = val_fraction
        # self._test_fraction = test_fraction

        # Data loader for train/val/test
        self._dataloader_params = dataloader_params

        # Augmentation setup
        self._augmentations = augmentations

    def setup(self, stage: Optional[str] = None) -> None:
        """
        Set up the dataset for each target set depending on the training stage.
        This is called by every process in distributed training.
        :param stage: Stage of training, can be "fit" or "test".
        """

        if stage is None:
            return

        sample_path_dict = split_sample_paths(self._cache_path, feature_names=["ground_raster", "objects_vector"])

        if stage == "fit":
            # Training Dataset
            assert len(sample_path_dict["train"]) > 0, "Splitter returned no training samples"
            self._train_set = create_dataset(
                sample_path_dict["train"],
                self._train_fraction,
                "train",
                self._augmentations,
            )

            # Validation Dataset
            assert len(sample_path_dict["val"]) > 0, "Splitter returned no validation samples"
            self._val_set = create_dataset(
                sample_path_dict["val"],
                self._val_fraction,
                "val",
                self._augmentations,
            )
        else:
            raise ValueError(f'Stage must be "fit", got ${stage}.')
        """
        elif stage == "test":
            # Validation Dataset
            assert len(sample_path_dict["test"]) > 0, "Splitter returned no validation samples"
            self._test_set = create_dataset(
                sample_path_dict["test"],
                self._test_fraction,
                "test",
                self._augmentations,
            )
        else:
            raise ValueError(f'Stage must be one of ["fit", "test"], got ${stage}.')
        """

    def teardown(self, stage: Optional[str] = None) -> None:
        """
        Clean up after a training stage.
        This is called by every process in distributed training.
        :param stage: Stage of training, can be "fit" or "test".
        """
        pass

    def train_dataloader(self) -> torch.utils.data.DataLoader:
        """
        Create the training dataloader.
        :raises RuntimeError: If this method is called without calling "setup()" first.
        :return: The instantiated torch dataloader.
        """
        if self._train_set is None:
            raise DataModuleNotSetupError

        return torch.utils.data.DataLoader(
            dataset=self._train_set,
            shuffle=True,
            collate_fn=FeatureCollate(),
            **self._dataloader_params,
        )

    def val_dataloader(self) -> torch.utils.data.DataLoader:
        """
        Create the validation dataloader.
        :raises RuntimeError: if this method is called without calling "setup()" first.
        :return: The instantiated torch dataloader.
        """
        if self._val_set is None:
            raise DataModuleNotSetupError

        return torch.utils.data.DataLoader(
            dataset=self._val_set,
            **self._dataloader_params,
            collate_fn=FeatureCollate(),
        )

    '''
    def test_dataloader(self) -> torch.utils.data.DataLoader:
        """
        Create the test dataloader.
        :raises RuntimeError: if this method is called without calling "setup()" first.
        :return: The instantiated torch dataloader.
        """
        if self._test_set is None:
            raise DataModuleNotSetupError

        return torch.utils.data.DataLoader(
            dataset=self._test_set, **self._dataloader_params, collate_fn=FeatureCollate()
        )
    '''

    def transfer_batch_to_device(
        self, batch: Tuple[FeaturesType, ...], device: torch.device, dataloader_idx: int
    ) -> Tuple[FeaturesType, ...]:
        """
        Transfer a batch to device.
        :param batch: Batch on origin device.
        :param device: Desired device.
        :return: Batch in new device.
        """
        return tuple(
            (
                move_features_type_to_device(batch[0], device),
                move_features_type_to_device(batch[1], device),
            )
        )
