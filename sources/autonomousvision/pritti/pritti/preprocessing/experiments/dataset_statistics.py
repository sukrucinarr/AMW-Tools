import csv
import json
import numpy as np
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt

from pathlib import Path
from typing import Dict, Any
from omegaconf import DictConfig

from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVectorElement,
    StatesIndex,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.raster_feature import RasterElement, GROUND_PRIMITIVES
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths


def run_dataset_statistics(cfg: DictConfig):
    autoencoder_cache_path = Path(cfg.cache.autoencoder_cache_path)

    vector_feature_builder = VectorFeatureBuilder()
    vector_feature_type = vector_feature_builder.get_feature_type()
    vector_feature_name = vector_feature_builder.get_feature_unique_name()

    raster_feature_builder = RasterFeatureBuilder()
    raster_feature_type = raster_feature_builder.get_feature_type()
    raster_feature_name = raster_feature_builder.get_feature_unique_name()

    sample_path_dict = split_sample_paths(
        autoencoder_cache_path, feature_names=[vector_feature_name, raster_feature_name]
    )

    state_values: Dict[str, Any] = {primitive: {} for primitive in NON_GROUND_PRIMITIVES}
    for entity_name in state_values.keys():
        state_values[entity_name]["states_min"] = np.full(StatesIndex.size(), np.inf, dtype=np.float32)
        state_values[entity_name]["states_max"] = np.full(StatesIndex.size(), -np.inf, dtype=np.float32)

    height_maps_values = {entity_name: {"z_min": np.inf, "z_max": -np.inf} for entity_name in GROUND_PRIMITIVES}

    entity_counts = []

    for split in ["train", "val"]:
        sample_paths = sample_path_dict.get(split)
        for sample_path in sample_paths:

            # Non ground primitives
            non_ground_feature_path = sample_path / f"{vector_feature_name}.gz"
            primitive_vector_raw = FeatureCachePickle().load_computed_feature_from_folder(
                non_ground_feature_path, vector_feature_type
            )
            for entity_name in NON_GROUND_PRIMITIVES:
                primitive_vector_element: PrimitiveVectorElement = getattr(primitive_vector_raw, entity_name)
                if len(primitive_vector_element.states) == 0:
                    continue
                elem_states = primitive_vector_element.states
                elem_mask = primitive_vector_element.mask  # shape: (*,) full with Trues
                num_elem_entities = len(elem_mask)
                if num_elem_entities == 0:
                    continue
                state_values[entity_name]["states_min"] = np.minimum(
                    state_values[entity_name]["states_min"], elem_states.min(axis=0)
                )
                state_values[entity_name]["states_max"] = np.maximum(
                    state_values[entity_name]["states_max"], elem_states.max(axis=0)
                )

                entity_counts.append([str(sample_path), entity_name, num_elem_entities])

            # Height maps
            height_maps_feature_path = sample_path / f"{raster_feature_name}.gz"
            height_maps = FeatureCachePickle().load_computed_feature_from_folder(
                height_maps_feature_path, raster_feature_type
            )

            for entity_name in GROUND_PRIMITIVES:
                raster_element: RasterElement = getattr(height_maps, entity_name)

                # Create a mask for valid height values
                valid_mask = ~np.isnan(raster_element.data)

                # Check if there are any valid values
                if not np.any(valid_mask):
                    continue  # Skip this raster if all values are np.nan

                # Calculate minimum and maximum while ignoring np.nan values
                current_min = raster_element.data[valid_mask].min()
                current_max = raster_element.data[valid_mask].max()

                # Update the height_maps_values using np.minimum and np.maximum
                height_maps_values[entity_name]["z_min"] = np.minimum(
                    height_maps_values[entity_name]["z_min"], current_min
                )
                height_maps_values[entity_name]["z_max"] = np.maximum(
                    height_maps_values[entity_name]["z_max"], current_max
                )

    all_min = np.full(StatesIndex.size(), np.inf, dtype=np.float32)
    all_max = np.full(StatesIndex.size(), -np.inf, dtype=np.float32)
    for entity_name in state_values.keys():
        all_min = np.minimum(all_min, state_values[entity_name]["states_min"])
        all_max = np.maximum(all_max, state_values[entity_name]["states_max"])

    state_values["all"] = {
        "states_min": all_min,
        "states_max": all_max,
    }

    for entity_name in state_values.keys():
        state_values[entity_name]["states_min"] = list(state_values[entity_name]["states_min"])
        state_values[entity_name]["states_max"] = list(state_values[entity_name]["states_max"])

    state_values.update(height_maps_values)

    # Save state_values dictionary to a JSON file
    with open(Path(cfg.cache.autoencoder_cache_path) / "min_max_values.json", "w") as jsonfile:
        json.dump(state_values, jsonfile, indent=4)

    # Write the CSV with path and entity count
    csv_path = Path(cfg.cache.autoencoder_cache_path) / "object_counts.csv"
    with open(csv_path, mode="w", newline="") as csvfile:
        csvwriter = csv.writer(csvfile)
        csvwriter.writerow(["path", "category_name", "num_primitives"])
        csvwriter.writerows(entity_counts)

    # Calculate predicted counts per object category
    df = pd.read_csv(csv_path)
    entity_names = df["category_name"].unique()

    sns.set(style="whitegrid")

    for entity in entity_names:
        entity_data = df[df["category_name"] == entity]["num_primitives"]
        percentile_95 = np.percentile(entity_data, 95)
        print(f"95th Percentile for {entity.capitalize()}: {percentile_95:.2f}")

        # Create a histogram for the current entity
        plt.figure(figsize=(8, 6))
        sns.histplot(entity_data, bins=20, kde=False, color="b", edgecolor="black")
        plt.axvline(
            percentile_95,
            color="r",
            linestyle="--",
            label=f"95th Percentile: {percentile_95:.2f}",
        )
        plt.title(f"Num. of Entities Histogram: {entity.capitalize()}", fontsize=16)
        plt.xlabel("Number of Entities", fontsize=14)
        plt.ylabel("Frequency", fontsize=14)
        plt.legend()
        plt.savefig(
            Path(cfg.cache.autoencoder_cache_path) / f"histogram_{entity}.png",
            format="png",
        )
        plt.show()

    return None
