"""Isaac Gym Preview 4 physics and AMO calibration used by the G1 scenes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Physics:
    gravity_m_s2: float = -9.81
    substeps: int = 1
    threads: int = 4
    tgs_solver: int = 1
    position_iterations: int = 4
    velocity_iterations: int = 0
    contact_offset_m: float = 0.002
    rest_offset_m: float = 0.0
    max_depenetration_m_s: float = 1.0
    bounce_threshold_m_s: float = 0.5
    buffer_multiplier: float = 5.0
    default_contact_pairs: int = 8 * 1024**2
    dense_scene_envs: int = 1024
    contact_pairs_per_env: int = 512
    spacing_m: float = 3.0
    robot_spawn_height_m: float = 0.793
    support_friction: float = 0.1
    support_rolling_friction: float = 0.02
    asset_thickness_m: float = 0.001
    asset_angular_damping: float = 0.01
    robot_thickness_m: float = 0.01
    robot_density: float = 0.001
    robot_armature: float = 0.001
    robot_velocity_limit: float = 1000.0
    vhacd_resolution: int = 300000


PHYSICS = Physics()


@dataclass(frozen=True)
class AMOParameters:
    # Order fixed by the checkpoint: vx, yaw rate, vy, height offset, yaw, pitch, roll.
    command_low: tuple = (-0.5, -6.28, -0.4, -0.5, -1.57, -0.52, -0.7)
    command_high: tuple = (0.5, 6.28, 0.4, 0.05, 1.57, 1.57, 0.7)
    angular_velocity_scale: float = 0.25
    joint_velocity_scale: float = 0.05
    action_scale: float = 0.25
    normalization_epsilon: float = 1e-8
    action_clip: float = 40.0
    history_ticks: int = 25
    recent_history_ticks: int = 10
    proprioception_size: int = 93
    gait_hz: float = 1.3
    stance_phase: float = 0.25
    swing_phase: float = 0.75
    phase_tolerance: float = 0.05
    standing_speed_m_s: float = 0.05


AMO = AMOParameters()
