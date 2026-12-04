"""DenseCRF refinement for PGM soft masks."""

import numpy as np
import pydensecrf.densecrf as dcrf
from pydensecrf.utils import unary_from_softmax


def dense_crf(
    image,
    foreground_probability,
    iterations=10,
    gaussian_weight=7,
    gaussian_xy_std=3,
    bilateral_weight=10,
    bilateral_xy_std=50,
    bilateral_rgb_std=5,
):
    """Refine one foreground probability map using its RGB image region."""
    if foreground_probability.shape != image.shape[:2]:
        raise ValueError("the CRF image and probability map must have equal sizes")

    foreground = np.asarray(foreground_probability, dtype=np.float32)
    foreground = np.clip(foreground, 1e-6, 1.0 - 1e-6)
    probabilities = np.ascontiguousarray(
        np.stack((1.0 - foreground, foreground), axis=0)
    )
    unary = np.ascontiguousarray(unary_from_softmax(probabilities))
    image = np.ascontiguousarray(image, dtype=np.uint8)
    height, width = foreground.shape

    model = dcrf.DenseCRF2D(width, height, 2)
    model.setUnaryEnergy(unary)
    model.addPairwiseGaussian(
        sxy=gaussian_xy_std,
        compat=gaussian_weight,
    )
    model.addPairwiseBilateral(
        sxy=bilateral_xy_std,
        srgb=bilateral_rgb_std,
        rgbim=image,
        compat=bilateral_weight,
    )
    posterior = np.asarray(model.inference(iterations), dtype=np.float32)
    posterior = posterior.reshape(2, height, width)
    return np.argmax(posterior, axis=0).astype(bool)
