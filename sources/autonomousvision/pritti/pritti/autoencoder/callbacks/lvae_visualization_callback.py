from typing import Any, List, Dict, Optional

import numpy as np
import matplotlib.pyplot as plt
from open3d.visualization.tensorboard_plugin import summary  # noqa

import torch
import torch.utils.data
import pytorch_lightning as pl

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.raster_feature import Raster, GROUND_PRIMITIVES
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveVectorElement,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.utils.feature_collagate import FeatureCollate
from pritti.common.features.utils.types import (
    FeaturesType,
    TargetsType,
    move_features_type_to_device,
)
from pritti.common.visualization.dummy import (
    get_open3d_geometries_from_vector,
    get_geometry_dict,
)
from pritti.common.features.lvae_matching_feature import LVAEMatchingFeature
from pritti.common.utils.utils import generate_distinct_colors
from pritti.preprocessing.raw_feature_processing import (
    create_mesh_from_object,
    get_transformation_matrix,
    transform_vertices,
    vertices_and_faces,
)

ABBREVIATION_DICT = {
    "vegetation_cuboid": "vc",
    "vegetation_ellipsoid": "ve",
    "vehicle_big": "vb",
    "vehicle_small": "vs",
    "two_wheelers": "tw",
    "human": "h",
    "construction_big": "cb",
    "construction_small": "cs",
    "pole": "p",
    "traffic_control": "tc",
    "object": "o",
}


def apply_colormap(height_map):

    # Height map here is normalized between [0,1]
    colormap = plt.get_cmap("viridis")
    colormap.set_bad(color="white")

    colored_array = colormap(height_map)  # Output shape: (H, W, 4)

    # Drop the alpha channel (last channel)
    colored_array = colored_array[..., :3]  # Shape: (H, W, 3)

    # Convert to Tensor
    img_tensor = torch.tensor(colored_array.transpose(2, 0, 1), dtype=torch.float32)  # Shape: (3, H, W)

    return img_tensor


def add_primitive(primitive_type: str, states, color):
    transformation_matrix = get_transformation_matrix(states)
    if primitive_type == "vegetation_ellipsoid":
        vertices, faces = vertices_and_faces["ellipsoid"]
    else:
        vertices, faces = vertices_and_faces["box"]

    vertices_final = transform_vertices(vertices, transformation_matrix)
    color_norm = np.array(color) / 255
    open3d_mesh = create_mesh_from_object(vertices_final, faces.astype(np.int32), color_norm)
    return open3d_mesh


class LVAEVisualizationCallback(pl.Callback):
    """
    Pytorch Lightning callback that visualizes the autoencoder inputs/outputs and logs them in Tensorboard.
    """

    def __init__(
        self,
        images_per_tile: int,
        num_train_tiles: int,
        num_val_tiles: int,
        config: LVAEConfig,
    ):
        """
        Initializes the LVAE visualization callback.
        :param images_per_tile: number of visualized samples (columns)
        :param num_train_tiles: number of visualized tiles from training set
        :param num_val_tiles: number of visualized tiles from validation set
        :param config: LVAEConfig object storting plotting parameters
        """
        super().__init__()

        self.custom_batch_size = images_per_tile
        self.num_train_images = num_train_tiles * images_per_tile
        self.num_val_images = num_val_tiles * images_per_tile
        self.config = config

        # lazy loaded
        self.train_dataloader: Optional[torch.utils.data.DataLoader] = None
        self.val_dataloader: Optional[torch.utils.data.DataLoader] = None

    def _initialize_dataloaders(self, datamodule: pl.LightningDataModule) -> None:
        """
        Initialize the dataloaders. This makes sure that the same examples are sampled
        every time for comparison during visualization.
        :param datamodule: lightning datamodule
        """
        train_set = datamodule.train_dataloader().dataset
        val_set = datamodule.val_dataloader().dataset

        self.train_dataloader = self._create_dataloader(train_set, self.num_train_images)
        self.val_dataloader = self._create_dataloader(val_set, self.num_val_images)

    def _create_dataloader(self, dataset: torch.utils.data.Dataset, num_samples: int) -> torch.utils.data.DataLoader:
        """
        Creates torch dataloader given dataset.
        :param dataset: torch dataset
        :param num_samples: size of random subset for visualization
        :return: torch dataloader of sampler subset
        """
        dataset_size = len(dataset)
        num_keep = min(dataset_size, num_samples)
        sampled_indices = np.random.choice(dataset_size, num_keep, replace=False)
        subset = torch.utils.data.Subset(dataset=dataset, indices=sampled_indices)
        return torch.utils.data.DataLoader(
            dataset=subset,
            batch_size=self.custom_batch_size,
            collate_fn=FeatureCollate(),
        )

    def _log_from_dataloader(
        self,
        pl_module: pl.LightningModule,
        dataloader: torch.utils.data.DataLoader,
        loggers: List[Any],
        training_step: int,
        prefix: str,
    ) -> None:
        """
        Visualizes and logs all examples from the input dataloader.
        :param pl_module: lightning module used for inference
        :param dataloader: torch dataloader
        :param loggers: list of loggers from the trainer
        :param training_step: global step in training
        :param prefix: prefix to add to the log tag
        """
        for batch_idx, batch in enumerate(dataloader):
            features: FeaturesType = batch[0]
            targets: TargetsType = batch[1]
            predictions = self._infer_model(pl_module, move_features_type_to_device(features, pl_module.device))

            self._log_batch(
                loggers,
                features,
                targets,
                predictions,
                batch_idx,
                training_step,
                prefix,
            )

    def _log_batch(
        self,
        loggers: List[Any],
        features: FeaturesType,
        targets: TargetsType,
        predictions: TargetsType,
        batch_idx: int,
        training_step: int,
        prefix: str,
    ) -> None:
        """
        Visualizes and logs a batch of data (features, targets, predictions) from the model.
        :param loggers: list of loggers from the trainer
        :param features: tensor of model features
        :param targets: tensor of model targets
        :param predictions: tensor of model predictions
        :param batch_idx: index of total batches to visualize
        :param training_step: global training step
        :param prefix: prefix to add to the log tag
        """

        output_raster = self._get_height_maps_from_features(targets, predictions)

        for logger in loggers:
            if isinstance(logger.experiment, torch.utils.tensorboard.SummaryWriter):
                for name, list_of_dicts in output_raster.items():  # name: [pred, gt]
                    for i, dict in enumerate(list_of_dicts):  # list of len bs * num_primitives

                        primitive_idx = i % len(GROUND_PRIMITIVES)

                        height_map = dict["height_map"]
                        mask = dict["mask"]
                        index = dict["index"]

                        # Create a unique tag for each channel
                        tag_mask = f"{prefix}_sample_{index}_{GROUND_PRIMITIVES[primitive_idx]}_mask_{name}"
                        tag_height_map = f"{prefix}_sample_{index}_{GROUND_PRIMITIVES[primitive_idx]}_height_{name}"

                        # Log the image for the specific channel
                        logger.experiment.add_image(
                            tag=tag_mask,
                            img_tensor=torch.from_numpy(mask),
                            global_step=training_step,
                            dataformats="HW",  # Single channel data (H, W)
                        )

                        img_tensor = apply_colormap(height_map)

                        # Log the image for the specific channel
                        logger.experiment.add_image(
                            tag=tag_height_map,
                            img_tensor=img_tensor,
                            global_step=training_step,
                            dataformats="CHW",
                        )

        """
        # Visualize Matching Quality Results
        output_matching = self._get_matching_quality_from_features(targets, predictions, matchings)
        for logger in loggers:
            if isinstance(logger.experiment, torch.utils.tensorboard.SummaryWriter):
                for (
                    primitive,
                    gt_pred_geometry_dict,
                ) in output_matching.items():  # primitive: ["vc", "ve", "v", "h", "c", "o"]
                    for name, list_of_geometries_dict in gt_pred_geometry_dict.items():  # name: ["gt", "pred"]
                        for geometry_dict in list_of_geometries_dict:

                            meshes = geometry_dict["meshes"]
                            index = geometry_dict["index"]

                            tag = f"{prefix}_sample_{index}_{ABBREVIATION_DICT[primitive]}_{name}"
                            logger.experiment.add_3d(
                                tag=tag,
                                data=meshes,
                                step=training_step,
                            )
        """

        # Visualize Open3D non-ground primitive meshes
        output = self._get_geometry_dict_from_features(targets, predictions)

        for logger in loggers:
            if isinstance(logger.experiment, torch.utils.tensorboard.SummaryWriter):
                for name, list_of_geometry_dicts in output.items():  # name: [pred, gt]
                    for geometry_dict in list_of_geometry_dicts:

                        meshes = geometry_dict["meshes"]
                        index = geometry_dict["index"]

                        tag = f"{prefix}_sample_{index}_{name}"
                        logger.experiment.add_3d(
                            tag=tag,
                            data=meshes,
                            step=training_step,
                        )

    def _get_height_maps_from_features(self, targets: TargetsType, predictions: TargetsType):
        """
        Create a list of RGB raster images from a batch of model data of features.
        :param targets: tensor of model targets
        :param predictions: tensor of model predictions
        :return: list of lists of open3d meshes
        """
        output_raster = {"pred": [], "gt": []}

        for gt_raster, pred_raster, index in zip(
            targets["raster"].clone().unpack(),
            predictions["raster"].clone().unpack(),
            targets["index"].clone().unpack(),
        ):

            gt_raster: Raster
            gt_raster = gt_raster.torch_to_numpy(apply_sigmoid=False)
            gt_raster = gt_raster.denormalize()

            pred_raster: Raster
            pred_raster = pred_raster.torch_to_numpy(
                apply_sigmoid=True
            )  # I removed the sigmoid layer inside BetaVAEDecoderWithMask so it predicts logits
            pred_raster = pred_raster.denormalize()

            sample_index = str(index.index[0].item())

            for primitive in GROUND_PRIMITIVES:
                gt_raster_element = getattr(gt_raster, primitive)
                gt_height_map = gt_raster_element.data  # (256, 256)
                gt_mask = gt_raster_element.mask  # (256, 256)

                data_dict = {
                    "height_map": gt_height_map,
                    "mask": gt_mask,
                    "index": sample_index,
                }
                output_raster["gt"].append(data_dict)

                pred_raster_element = getattr(pred_raster, primitive)
                pred_height_map = pred_raster_element.data  # (256, 256)
                pred_mask = pred_raster_element.mask

                data_dict = {
                    "height_map": pred_height_map,
                    "mask": pred_mask,
                    "index": sample_index,
                }
                output_raster["pred"].append(data_dict)

        return output_raster

    def _get_matching_quality_from_features(
        self,
        targets: TargetsType,
        predictions: TargetsType,
        matchings: Dict[str, LVAEMatchingFeature],
    ):
        output = {primitive: {"gt": [], "pred": []} for primitive in NON_GROUND_PRIMITIVES}

        for b, (gt_primitive_vector, pred_primitive_vector, index) in enumerate(
            zip(
                targets["primitive_vector"].clone().unpack(),
                predictions["primitive_vector"].clone().unpack(),
                targets["index"].clone().unpack(),
            )
        ):

            sample_index = str(index.index[0].item())

            pred_primitive_vector: PrimitiveVector
            pred_primitive_vector = pred_primitive_vector.torch_to_numpy(apply_sigmoid=True).denormalize(self.config)

            gt_primitive_vector: PrimitiveVector
            gt_primitive_vector = gt_primitive_vector.torch_to_numpy(apply_sigmoid=False).denormalize(self.config)

            for primitive in NON_GROUND_PRIMITIVES:
                matching = matchings.get(primitive + "_matching")
                gt_primitives_idx = [
                    j for _, j in matching.indices
                ]  # list with len equal to bs, each element is a tensor of size num_x_queries

                pred_primitive_vector_element: PrimitiveVectorElement = getattr(pred_primitive_vector, primitive)

                gt_primitive_vector_element: PrimitiveVectorElement = getattr(gt_primitive_vector, primitive)

                num_queries = pred_primitive_vector_element.states.shape[0]
                colors = generate_distinct_colors(num_queries)

                pred_primitives, gt_primitives = [], []

                for p in range(num_queries):
                    pred_states = pred_primitive_vector_element.states[p]
                    pred_p = pred_primitive_vector_element.mask[p]
                    draw_pred_element = pred_p > self.config.threshold

                    gt_primitive_idx = gt_primitives_idx[b][p]
                    gt_states = gt_primitive_vector_element.states[gt_primitive_idx]
                    gt_p = gt_primitive_vector_element.mask[gt_primitive_idx]
                    draw_gt_element = gt_p

                    if draw_pred_element:
                        open3d_mesh = add_primitive(primitive, pred_states, colors[gt_primitive_idx])
                        pred_primitives.append(open3d_mesh)

                    if draw_gt_element:
                        open3d_mesh = add_primitive(primitive, gt_states, colors[gt_primitive_idx])
                        gt_primitives.append(open3d_mesh)

                # primitives = [gt_primitives, pred_primitives]
                if gt_primitives:
                    data_dict = {
                        "meshes": get_geometry_dict([gt_primitives]),
                        "index": sample_index,
                    }
                    output[primitive]["gt"].append(data_dict)
                if pred_primitives:
                    data_dict = {
                        "meshes": get_geometry_dict([pred_primitives]),
                        "index": sample_index,
                    }
                    output[primitive]["pred"].append(data_dict)

        return output

    def _get_geometry_dict_from_features(self, targets: TargetsType, predictions: TargetsType):
        """
        Create a list of RGB raster images from a batch of model data of features.
        :param targets: tensor of model targets
        :param predictions: tensor of model predictions
        :return: list of lists of open3d meshes
        """
        output = {"pred": [], "gt": []}

        for gt_primitive_vector, pred_primitive_vector, index in zip(
            targets["primitive_vector"].clone().unpack(),
            predictions["primitive_vector"].clone().unpack(),
            targets["index"].clone().unpack(),
        ):

            sample_index = str(index.index[0].item())

            pred_primitive_vector: PrimitiveVector
            pred_primitive_vector = pred_primitive_vector.torch_to_numpy(apply_sigmoid=True).denormalize(self.config)
            pred_open3d_geometries = get_open3d_geometries_from_vector(
                primitive_vector=pred_primitive_vector,
                config=self.config,
            )
            pred_open3d_geometries = get_geometry_dict(pred_open3d_geometries)
            data_dict = {
                "meshes": pred_open3d_geometries,
                "index": sample_index,
            }
            output["pred"].append(data_dict)

            gt_primitive_vector: PrimitiveVector
            gt_primitive_vector = gt_primitive_vector.torch_to_numpy(apply_sigmoid=False).denormalize(self.config)
            gt_open3d_geometries = get_open3d_geometries_from_vector(
                primitive_vector=gt_primitive_vector,
                config=self.config,
            )
            gt_open3d_geometries = get_geometry_dict(gt_open3d_geometries)
            data_dict = {
                "meshes": gt_open3d_geometries,
                "index": sample_index,
            }
            output["gt"].append(data_dict)

        return output

    def _infer_model(self, pl_module: pl.LightningModule, features: FeaturesType) -> TargetsType:
        """
        Make an inference of the input batch features given a model.
        :param pl_module: lightning model
        :param features: model inputs
        :return: model predictions
        """
        with torch.no_grad():
            pl_module.eval()
            predictions = move_features_type_to_device(pl_module(features), torch.device("cpu"))
            pl_module.train()

        return predictions

    def on_train_epoch_end(
        self,
        trainer: pl.Trainer,
        pl_module: pl.LightningModule,
        unused: Optional = None,  # type: ignore
    ) -> None:
        """
        Visualizes and logs training examples at the end of the epoch.
        :param trainer: lightning trainer
        :param pl_module: lightning module
        """
        assert hasattr(trainer, "datamodule"), "Trainer missing datamodule attribute"
        assert hasattr(trainer, "global_step"), "Trainer missing global_step attribute"

        if self.train_dataloader is None:
            self._initialize_dataloaders(trainer.datamodule)

        self._log_from_dataloader(
            pl_module,
            self.train_dataloader,
            trainer.loggers,
            trainer.global_step,
            "train",
        )

    def on_validation_epoch_end(
        self,
        trainer: pl.Trainer,
        pl_module: pl.LightningModule,
        unused: Optional = None,  # type: ignore
    ) -> None:
        """
        Visualizes and logs validation examples at the end of the epoch.
        :param trainer: lightning trainer
        :param pl_module: lightning module
        """
        assert hasattr(trainer, "datamodule"), "Trainer missing datamodule attribute"
        assert hasattr(trainer, "global_step"), "Trainer missing global_step attribute"

        if self.val_dataloader is None:
            self._initialize_dataloaders(trainer.datamodule)

        self._log_from_dataloader(pl_module, self.val_dataloader, trainer.loggers, trainer.global_step, "val")
