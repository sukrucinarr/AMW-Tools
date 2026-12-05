import gzip
import pathlib
import pickle
from typing import Type

from pritti.common.features.abstract_feature import AbstractFeature


class FeatureCachePickle:
    """
    Store features with pickle
    """

    def exists_feature_cache(self, feature_file: pathlib.Path) -> bool:
        """Inherited, see superclass."""
        return pathlib.Path(self.with_extension(feature_file)).exists()

    def with_extension(self, feature_file: pathlib.Path) -> str:
        """Inherited, see superclass."""
        return str(feature_file.with_suffix(".gz"))

    def store_computed_feature_to_folder(self, feature_file: pathlib.Path, feature: AbstractFeature) -> bool:
        """Inherited, see superclass."""
        serializable_dict = feature.serialize()
        # Use compresslevel = 1 to compress the size but also has fast write and read.
        with gzip.open(self.with_extension(feature_file), "wb", compresslevel=1) as f:
            pickle.dump(serializable_dict, f)
        return True

    def load_computed_feature_from_folder(
        self, feature_file: pathlib.Path, feature_type: Type[AbstractFeature]
    ) -> AbstractFeature:
        """Inherited, see superclass."""
        with gzip.open(self.with_extension(feature_file), "rb") as f:
            data = pickle.load(f)
        return feature_type.deserialize(data)
