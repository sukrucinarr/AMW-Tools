from dataclasses import dataclass
from pathlib import Path
from typing import List
from datasets.builder import BuilderConfig

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig


@dataclass
class LVAELatentBuilderConfig(BuilderConfig):

    latent_name: str = "lvae_latent"
    lvae_config: LVAEConfig = LVAEConfig()

    def find_file_paths(self, root_path: Path) -> List[Path]:
        """
        Search for latent features in cache.
        :param root_path: root path of cache
        :return: list of latent file paths
        """

        # TODO: move somewhere else
        file_paths: List[Path] = []
        for sequence_path in root_path.iterdir():
            if sequence_path.name == "metadata":
                continue
            for split_path in sequence_path.iterdir():
                for frame_path in split_path.iterdir():
                    if (frame_path / f"{self.latent_name}.gz").is_file():
                        file_paths.append(frame_path)

        return file_paths
