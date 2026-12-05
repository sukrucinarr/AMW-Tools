import colorsys
import numpy as np


def generate_distinct_colors(n):
    colors = []
    for i in range(n):
        hue = i / n
        saturation = 0.6 + 0.4 * ((i % 3) / 2)  # Varying saturation more
        lightness = 0.4 + 0.4 * ((i % 4) / 3)  # Varying lightness more
        rgb = colorsys.hls_to_rgb(hue, lightness, saturation)
        rgb_255 = tuple(int(c * 255) for c in rgb)
        colors.append(rgb_255)
    return colors


def ensure_right_handed(vectors):
    # Compute the cross product of the first two vectors
    cross_product = np.cross(vectors[:, 0], vectors[:, 1])
    # Check if the cross product is in the same direction as the third vector
    dot_product = np.dot(cross_product, vectors[:, 2])
    if dot_product < 0:
        # Flip the sign of the third vector to ensure right-handed system
        vectors[:, 2] = -vectors[:, 2]
    return vectors
