import torch
from torch.utils.data import Dataset
import numpy as np
import sys

from pytorch3d.ops import SubdivideMeshes
from pytorch3d.structures import Meshes, join_meshes_as_scene
from pytorch3d.renderer import TexturesVertex

from pritti.common.features.raster_feature import GROUND_PRIMITIVES


class LayoutDataset(Dataset):
    def __init__(self, layout_path):
        super().__init__()
        self.layout_path = layout_path

    def load_layout(self):
        layout = np.load(self.layout_path, allow_pickle=True).item()

        objs = layout["objs"]
        type = layout["type"]
        poses = layout["poses"]

        # KITTI360 intrinsic
        self.intrinsic = np.array(
            [
                [552.554261, 0.0, 256 - (1408 / 2 - 682.049453)],
                [0.0, 552.554261, 256.0 - (376 / 2 - 238.769549)],
                [0.0, 0.0, 1.0],
            ]
        )

        meshes = []

        for obj in objs:

            verts = obj["vertices"]  # (num_of_vertices, 3)
            faces = obj["faces"]
            vertex_colors = obj["vertex_colors"]
            transform = obj["transform"]

            verts_h = np.concatenate([verts, np.ones_like(verts[..., :1])], axis=-1)  # (num_of_vertices, 4)
            verts_h = (transform @ (verts_h.T)).T
            verts = verts_h[..., :3]
            mesh = Meshes(
                verts=[torch.from_numpy(verts).float()],
                faces=[torch.from_numpy(faces).long()],
            )

            if type == "ground_truth" and obj["name"] in GROUND_PRIMITIVES:
                num_subdivision = 5
            else:
                num_subdivision = 0

            for i in range(num_subdivision):
                mesh = SubdivideMeshes()(mesh)

            if num_subdivision:
                new_num_vertices = len(mesh.verts_packed())
                repeated_vertex_colors = np.full((new_num_vertices, 3), vertex_colors[0])
                rgbs = torch.from_numpy(repeated_vertex_colors).float().to(mesh.verts_packed())
            else:
                rgbs = torch.from_numpy(vertex_colors).float().to(mesh.verts_packed())
            textures = TexturesVertex([rgbs])
            mesh.textures = textures

            meshes.append(mesh)

        num_meshes = len(meshes)
        join_meshes = join_meshes_as_scene(meshes)
        verts = join_meshes.verts_packed()
        faces = join_meshes.faces_packed()
        textures = join_meshes.textures.verts_features_packed()

        num_verts = verts.shape[0]
        num_faces = faces.shape[0]

        print(f"Got {num_meshes} meshes, {num_verts} verts, {num_faces} faces.")
        sys.stdout.flush()

        data_dict = {}
        data_dict["vertices"] = verts
        data_dict["faces"] = faces
        data_dict["rgbs"] = textures
        data_dict["type"] = type
        data_dict["poses"] = poses
        data_dict["intrinsic"] = self.intrinsic

        return data_dict

    def __getitem__(self, index):

        data_dict = self.load_layout()
        return data_dict
