"""Full-Gram CUDA KCI, matching causal-learn 0.1.4.5's default gamma-null KCI.

No low-rank approximation or observation subsampling is used. The reference's
retained-eigenvector products U are never materialized: UU' = Kx_filtered *
Ky_filtered, so trace(U'U) and ||U'U||_F equal the corresponding UU' moments.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import gamma


class CudaKCI:
    def __init__(self, data):
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError('Full KCI requires CUDA; no silent CPU fallback')
        self.torch = torch
        self.device = 'cuda:0'
        x = torch.as_tensor(data, dtype=torch.float64, device=self.device)
        if x.ndim != 2 or not torch.isfinite(x).all() or (x.std(0, correction=1) <= 0).any():
            raise ValueError('KCI requires finite, nonconstant columns')
        self.x = (x-x.mean(0))/x.std(0, correction=1)
        self.n = len(x)
        self.dist = [(self.x[:, i, None]-self.x[None, :, i]).square() for i in range(x.shape[1])]
        self.cache = {}

    @staticmethod
    def center(k):
        return k-k.mean(0, keepdim=True)-k.mean(1, keepdim=True)+k.mean()

    def setup(self, conditioning):
        z = tuple(sorted(conditioning))
        if not z:
            raise ValueError('Use unconditional HSIC for an empty conditioning set')
        if z not in self.cache:
            # Bounded cache: a full Rz costs 8 MB at n=1000.
            if len(self.cache) >= 10:
                self.cache.pop(next(iter(self.cache)))
            torch = self.torch
            width = 1.2 if self.n < 200 else .7 if self.n < 1200 else .4
            theta = 1/(width**2 * len(z))
            distance = sum(self.dist[j] for j in z)
            kz = self.center(torch.exp(-.5*theta*distance))
            regularized = kz+1e-3*torch.eye(self.n, dtype=torch.float64, device=self.device)
            # Kz + epsilon I is positive definite; its inverse equals its pseudoinverse.
            factor = torch.linalg.cholesky(regularized)
            residualizer = 1e-3*torch.cholesky_inverse(factor)
            self.cache[z] = (theta, distance, residualizer)
        return self.cache[z]

    def compute(self, i, j, conditioning):
        torch = self.torch
        theta, dz, residualizer = self.setup(conditioning)
        kx = self.center(torch.exp(-.5*theta*(self.dist[i]+.25*dz)))
        ky = self.center(torch.exp(-.5*theta*self.dist[j]))
        rx = residualizer @ kx @ residualizer
        ry = residualizer @ ky @ residualizer
        statistic = torch.sum(rx*ry)
        denominator = torch.linalg.vector_norm(rx)*torch.linalg.vector_norm(ry)
        strength = statistic/denominator
        def filtered(k):
            values, vectors = torch.linalg.eigh((k+k.T)*.5)
            keep = values > values.max()*1e-5
            return (vectors[:, keep]*values[keep]) @ vectors[:, keep].T
        fx, fy = filtered(rx), filtered(ry)
        product = fx*fy
        mean = torch.trace(product)
        variance = 2*torch.sum(product.square())
        values = torch.stack((statistic, strength, mean, variance)).detach().cpu().numpy()
        statistic, strength, mean, variance = map(float, values)
        if not np.isfinite(values).all() or min(mean, variance) <= 0:
            raise ValueError('Degenerate KCI null moments')
        shape, scale = mean*mean/variance, variance/mean
        p = float(gamma.sf(statistic, shape, scale=scale))
        return {'p':p, 'statistic':statistic, 'normalized_strength':float(np.clip(strength, 0, 1)),
                'null_shape':shape, 'null_scale':scale, 'n':self.n}
