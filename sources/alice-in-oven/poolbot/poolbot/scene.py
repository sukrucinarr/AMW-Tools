"""Isaac Lab scene of the G1 holding its cue beside the pool table."""
import math

import isaaclab.envs.mdp as mdp
import isaaclab.sim as sim
import torch
from isaaclab.actuators import ImplicitActuatorCfg
from isaaclab.assets import ArticulationCfg, AssetBaseCfg, RigidObjectCfg
from isaaclab.envs import ManagerBasedRLEnv, ManagerBasedRLEnvCfg
from isaaclab.envs.mdp.actions import JointPositionActionCfg
from isaaclab.managers import EventTermCfg, ObservationGroupCfg, ObservationTermCfg, SceneEntityCfg, TerminationTermCfg
from isaaclab.scene import InteractiveSceneCfg
from isaaclab.sensors import ContactSensorCfg
from isaaclab.utils import configclass

from .robot import ALL_JOINTS, ASSET, HAND_JOINTS, POLICY_JOINTS, hold_gains
from .table import PARKED, attach_table


@configclass
class SceneCfg(InteractiveSceneCfg):
    robot = ArticulationCfg(
        prim_path='{ENV_REGEX_NS}/Robot',
        spawn=sim.UsdFileCfg(usd_path='', activate_contact_sensors=True),
        init_state=ArticulationCfg.InitialStateCfg(pos=(0., 0., .74)), actuators={})
    cue = RigidObjectCfg(prim_path='{ENV_REGEX_NS}/Robot/Cue', spawn=None)
    ground = AssetBaseCfg(
        prim_path='/World/offlineGround',
        spawn=sim.CuboidCfg(size=(500., 500., .2), collision_props=sim.CollisionPropertiesCfg(collision_enabled=True),
                            physics_material=sim.RigidBodyMaterialCfg(static_friction=1., dynamic_friction=1., restitution=0.)),
        init_state=AssetBaseCfg.InitialStateCfg(pos=(0., 0., -.1)), collision_group=-1)
    contact_forces = ContactSensorCfg(prim_path='{ENV_REGEX_NS}/Robot/.*', history_length=3, track_air_time=True)


@configclass
class PolicyObsCfg(ObservationGroupCfg):
    base_ang_vel = ObservationTermCfg(func=mdp.base_ang_vel)
    projected_gravity = ObservationTermCfg(func=mdp.projected_gravity)
    joint_pos = ObservationTermCfg(func=mdp.joint_pos_rel, params={
        'asset_cfg': SceneEntityCfg('robot', joint_names=list(POLICY_JOINTS), preserve_order=True)})
    joint_vel = ObservationTermCfg(func=mdp.joint_vel_rel, params={
        'asset_cfg': SceneEntityCfg('robot', joint_names=list(POLICY_JOINTS), preserve_order=True)})
    last_action = ObservationTermCfg(func=mdp.last_action)

    def __post_init__(self):
        self.concatenate_terms = True
        self.enable_corruption = False


@configclass
class ObservationsCfg:
    policy: PolicyObsCfg = PolicyObsCfg()


@configclass
class ActionsCfg:
    joint_pos = JointPositionActionCfg(asset_name='robot', joint_names=list(POLICY_JOINTS), preserve_order=True, scale=1.,
                                       use_default_offset=False)


@configclass
class EventsCfg:
    physics_material: EventTermCfg = None
    add_torso_mass: EventTermCfg = None
    actuator_gains: EventTermCfg = None


@configclass
class RewardsCfg:
    pass


@configclass
class TerminationsCfg:
    timeout = TerminationTermCfg(func=mdp.time_out, time_out=True)


@configclass
class EnvCfg(ManagerBasedRLEnvCfg):
    scene: SceneCfg = SceneCfg(num_envs=1, env_spacing=2.5, replicate_physics=True)
    observations: ObservationsCfg = ObservationsCfg()
    actions: ActionsCfg = ActionsCfg()
    events: EventsCfg = EventsCfg()
    rewards: RewardsCfg = RewardsCfg()
    terminations: TerminationsCfg = TerminationsCfg()
    commands = None
    curriculum = None

    def __post_init__(self):
        self.decimation = 4
        self.episode_length_s = 10.
        self.sim.dt = .005
        self.sim.render_interval = self.decimation


def actuator(joints, gains=None, armature=None):
    """Implicit PD over `joints`: gains {joint: (kp, kd, effort)} with a shared armature, or the holding PD."""
    joints = list(joints)
    if gains is None:
        held = {j: hold_gains(j) for j in joints}
        return ImplicitActuatorCfg(joint_names_expr=joints, stiffness={j: g[0] for j, g in held.items()},
                                   damping={j: g[1] for j, g in held.items()}, armature={j: g[2] for j, g in held.items()})
    return ImplicitActuatorCfg(joint_names_expr=joints, stiffness={j: g[0] for j, g in gains.items()},
                               damping={j: g[1] for j, g in gains.items()}, effort_limit_sim={j: g[2] for j, g in gains.items()},
                               armature={j: armature for j in joints})


def ball(prim, radius, props, color, xy, contact):
    """A pool ball: a rigid sphere sharing the ball material."""
    return RigidObjectCfg(
        prim_path='{ENV_REGEX_NS}/' + prim,
        spawn=sim.SphereCfg(
            radius=radius, activate_contact_sensors=contact,
            rigid_props=sim.RigidBodyPropertiesCfg(disable_gravity=False, kinematic_enabled=False, linear_damping=0.,
                                                   angular_damping=props['angular_damping'], max_depenetration_velocity=1.),
            mass_props=sim.MassPropertiesCfg(mass=props['mass_kg']), collision_props=sim.CollisionPropertiesCfg(),
            physics_material_path='/World/BilliardsPhysicsMaterials/ball',
            physics_material=sim.RigidBodyMaterialCfg(static_friction=props['static_friction'],
                                                      dynamic_friction=props['dynamic_friction'],
                                                      restitution=props['restitution']),
            visual_material=sim.PreviewSurfaceCfg(diffuse_color=tuple(float(c) for c in color))),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(float(xy[0]), float(xy[1]), radius + .002)))


def make_env(*, num_envs, env_spacing, device, seed, nominal, actuators, table, boxes, dr, dr_joints, balls=None,
             bounce_threshold=None, asset=ASSET):
    """Build the env. actuators: {group: ImplicitActuatorCfg}, the rest of the joints get the holding PD.
    balls: optional dict(radius, props, colors {i: rgb}, objects) adding the cue ball, `objects` object balls parked
    beside it and a cue-to-cue-ball contact sensor."""
    cfg = EnvCfg()
    cfg.seed = seed
    cfg.scene.num_envs = num_envs
    cfg.scene.env_spacing = float(env_spacing)
    cfg.sim.device = device
    cfg.sim.physx.gpu_max_rigid_patch_count = max(cfg.sim.physx.gpu_max_rigid_patch_count, 2 ** 20)
    robot = cfg.scene.robot
    robot.spawn.usd_path = str(asset)
    robot.spawn.articulation_props = sim.ArticulationRootPropertiesCfg(fix_root_link=False)
    robot.init_state.pos = tuple(nominal['root_pos'])
    robot.init_state.rot = tuple(nominal['root_quat'])
    robot.init_state.joint_pos = {**dict(zip(POLICY_JOINTS, nominal['q_nom'])), **{j: 0. for j in HAND_JOINTS}}
    robot.init_state.joint_vel = {j: 0. for j in ALL_JOINTS}
    driven = {j for a in actuators.values() for j in a.joint_names_expr}
    robot.actuators = dict(actuators, held=actuator(j for j in ALL_JOINTS if j not in driven))
    attach_table(cfg.scene, table, boxes)
    if balls is not None:
        r, props, colors = balls['radius'], balls['props'], balls['colors']
        cfg.scene.cue_ball = ball('CueBall', r, props, colors[0], PARKED, True)
        for i in range(1, balls['objects'] + 1):
            setattr(cfg.scene, 'ball_%d' % i, ball('Ball%d' % i, r, props, colors[i], (PARKED[0] - .1 * i, PARKED[1]), False))
        cfg.scene.cue_ball_contact = ContactSensorCfg(prim_path='{ENV_REGEX_NS}/Robot/Cue', update_period=0., history_length=1,
                                                      filter_prim_paths_expr=['{ENV_REGEX_NS}/CueBall'])
    ground = cfg.scene.ground.spawn
    side = (math.ceil(math.sqrt(num_envs)) + 2) * cfg.scene.env_spacing + 20.
    ground.size = (max(ground.size[0], side), max(ground.size[1], side), ground.size[2])
    cfg.events.physics_material = EventTermCfg(func=mdp.randomize_rigid_body_material, mode='startup', params=dict(
        asset_cfg=SceneEntityCfg('robot', body_names='.*'), static_friction_range=tuple(dr['friction']),
        dynamic_friction_range=tuple(dr['friction']), restitution_range=(0., 0.), num_buckets=dr['friction_buckets']))
    cfg.events.add_torso_mass = EventTermCfg(func=mdp.randomize_rigid_body_mass, mode='startup', params=dict(
        asset_cfg=SceneEntityCfg('robot', body_names='torso_link'), mass_distribution_params=tuple(dr['torso_added_mass_kg']),
        operation='add'))
    cfg.events.actuator_gains = EventTermCfg(func=mdp.randomize_actuator_gains, mode='startup', params=dict(
        asset_cfg=SceneEntityCfg('robot', joint_names=list(dr_joints), preserve_order=True),
        stiffness_distribution_params=tuple(dr['gain_scale']), damping_distribution_params=tuple(dr['gain_scale']),
        operation='scale'))
    if bounce_threshold is not None:
        cfg.sim.physx.bounce_threshold_velocity = float(bounce_threshold)
    return ManagerBasedRLEnv(cfg=cfg)


def set_cue_restitution(env, restitution):
    """Set the restitution of every cue collision shape (after the startup material event)."""
    view = env.scene['cue'].root_physx_view
    materials = view.get_material_properties()
    materials[..., 2] = float(restitution)
    view.set_material_properties(materials, torch.arange(env.num_envs))
