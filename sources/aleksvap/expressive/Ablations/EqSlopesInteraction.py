import torch
from pykeen.nn.modules import Interaction

from Utils import preprocess_entities


class EqSlopesInteraction(Interaction):
    relation_shape = ('e',)
    entity_shape = ('d',)

    def __init__(self, p: int, embedding_dim: int, tanh_map: bool = True):
        super().__init__()
        self.p = p  # Norm that shall be used (either 1 or 2)
        self.tanh_map = tanh_map
        # Initialize the global slope as a trainable parameter
        self.s = torch.empty(2 * embedding_dim, requires_grad=True).cuda()

    def reset_parameters(self):
        super().reset_parameters()
        torch.nn.init.normal_(self.s)

    def get_score(self, d_h, d_t, c_h, c_t, s_h, s_t, h, t):
        # Calculate the score of the triple

        d = torch.cat((d_h, d_t), dim=-1)  # distance
        c = torch.cat((c_h, c_t), dim=-1)  # centers
        s = torch.cat((s_t, s_h), dim=-1)  # slopes

        # Expand h and t (broadcast) to the same shape
        h_b, t_b = torch.broadcast_tensors(h, t)
        # Concatenate on the last dimension
        ht = torch.cat((h_b, t_b), dim=-1)

        t_b2, h_b2 = torch.broadcast_tensors(t, h)
        th = torch.cat((t_b2, h_b2), dim=-1)

        # Calculate the contextualized positions
        contextualized_pos = torch.abs(ht - c - torch.mul(s, th))

        # Check whether the pair (h,t) is inside the hyper-parallelogram
        is_entity_pair_within_para = torch.le(contextualized_pos, d).all(dim=-1)

        w = 2 * d + 1
        k = torch.mul(0.5 * (w - 1), (w - 1 / w))
        dist = torch.mul(contextualized_pos, w) - k

        # For all points inside the hyper-parallelogram, compute the inside distance
        dist[is_entity_pair_within_para] = torch.div(contextualized_pos, w)[
            is_entity_pair_within_para
        ]

        # Compute the score
        return -dist.norm(p=self.p, dim=-1)

    def preprocess_relations(self, r, tanh_map=True):
        # Split the relation embedding into its four components: d_h, d_t, c_h, c_t
        d_h, d_t, c_h, c_t = r.tensor_split(4, dim=-1)

        ReLU = torch.nn.ReLU()

        d_h = torch.abs(d_h)
        d_t = torch.abs(d_t)

        if tanh_map:
            d_h = torch.tanh(d_h)
            d_t = torch.tanh(d_t)
            c_h = torch.tanh(c_h)
            c_t = torch.tanh(c_t)
        else:
            d_h = ReLU(d_h)
            d_t = ReLU(d_t)

        # Expand self.s to have the same dimensionality as d_h
        s = self.s[(None,) * (len(d_h.shape) - 1)]
        s_h, s_t = s.tensor_split(2, dim=-1)

        return d_h, d_t, c_h, c_t, s_h, s_t

    def forward(self, h, r, t):
        d_h, d_t, c_h, c_t, s_h, s_t = self.preprocess_relations(
            r, tanh_map=self.tanh_map
        )

        h, t = preprocess_entities([h, t], tanh_map=self.tanh_map)

        return self.get_score(d_h, d_t, c_h, c_t, s_h, s_t, h, t)
