"""Head-camera extrinsics, optical limits and image-based neck control."""

from math import pi

CAMERA_LINK = "camera_holder"
CAMERA_MOUNT_XYZ_M = (-0.0088, 0.037, 0.0475)
CAMERA_MOUNT_RPY_RAD = (-pi / 2, pi, 0.0)
# Isaac Gym camera coordinates to x-right, y-down, z-forward (XYZ / XYZW).
OPTICAL_FRAME = (0, 0, 0, -0.5, 0.5, -0.5, 0.5)
IMAGE_SIZE_PX = (640, 480)
HORIZONTAL_FOV_DEG = 55.67
DEPTH_RANGE_M = (0.1, 2.0)
NECK_GAIN = 5.0
NECK_RATE_LIMIT_RAD_S = 1.0
SEARCH_PITCH_AMPLITUDE = 0.4
SEARCH_PITCH_FREQUENCY_RATIO = 2.0
OBJECT_LABEL = 1
CUP_LABEL = 2
