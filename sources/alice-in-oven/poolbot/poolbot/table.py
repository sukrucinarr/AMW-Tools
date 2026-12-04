"""Pool table geometry and its static collision boxes.

Table frame: origin at the cloth centre, x along the length, z up. The env frame places the table at `center` with
`yaw`. Pockets are square cutouts in the cloth slab with catch trays below them.
"""
import math
from dataclasses import dataclass

MATERIALS = {'cloth': (.035, .02, .15, (.025, .18, .07)),
             'rail': (.20, .12, .72, (.025, .18, .07)),
             'wood': (.5, .4, .1, (.22, .10, .035))}
# Env-frame xy where balls wait off the table.
PARKED = (-2.5, -2.5)


@dataclass(frozen=True)
class Table:
    length: float = 1.40
    width: float = .63
    surface_z: float = .70
    radius: float = .028575
    pocket_half: float = .05
    rail_width: float = .06
    rail_height: float = .033
    thickness: float = .08
    center: tuple = (1.43, 0.)
    yaw: float = 0.

    @classmethod
    def from_config(cls, c):
        return cls(length=float(c['length']), width=float(c['width']), surface_z=float(c['surface_z']),
                   radius=float(c['ball_radius']), pocket_half=float(c['pocket_half']), rail_width=float(c['rail_width']),
                   rail_height=float(c['rail_height']), thickness=float(c['thickness']),
                   center=tuple(float(x) for x in c['center']), yaw=float(c['yaw']))

    def world(self, p):
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return (self.center[0] + c * p[0] - s * p[1], self.center[1] + s * p[0] + c * p[1], p[2])

    def local(self, p):
        x, y = p[0] - self.center[0], p[1] - self.center[1]
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        return (c * x + s * y, -s * x + c * y, p[2])

    def pockets(self):
        return tuple((x, y) for y in (-self.width / 2, self.width / 2) for x in (-self.length / 2, 0., self.length / 2))

    def cutouts(self):
        a, b, h = self.length / 2, self.width / 2, self.pocket_half
        return tuple((max(-a, x - h), min(a, x + h), max(-b, y - h), min(b, y + h)) for x, y in self.pockets())

    def supported(self, x, y):
        return abs(x) <= self.length / 2 and abs(y) <= self.width / 2 and not any(
            x0 < x < x1 and y0 < y < y1 for x0, x1, y0, y1 in self.cutouts())


@dataclass(frozen=True)
class Box:
    name: str
    pos: tuple
    size: tuple
    material: str


def box_params(c):
    """Keyword arguments of boxes() from a table config."""
    return dict(leg_inset=tuple(c['leg_inset']), leg_size=float(c['leg_size']), tray_margin=float(c['tray_margin']),
                tray_z=float(c['tray_z']), tray_thickness=float(c['tray_thickness']))


def boxes(t, leg_inset=(.30, .25), leg_size=.10, tray_margin=.05, tray_z=.12, tray_thickness=.03):
    """Table-frame boxes: the cloth slab cut into cells around the pockets, six rails, four legs and six catch trays
    clipped to the outer rail rectangle."""
    a, b, h = t.length / 2, t.width / 2, t.pocket_half
    xs = sorted({-a, a, *[v for hole in t.cutouts() for v in hole[:2]]})
    ys = sorted({-b, b, *[v for hole in t.cutouts() for v in hole[2:]]})
    result = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            if t.supported(x, y):
                result.append(Box(f'cloth_{len(result)}', (x, y, t.surface_z - t.thickness / 2),
                                  (x1 - x0, y1 - y0, t.thickness), 'cloth'))
    for sy in (-1, 1):
        for x0, x1 in ((-a + h, -h), (h, a - h)):
            result.append(Box(f'rail_{len(result)}', ((x0 + x1) / 2, sy * (b + t.rail_width / 2), t.surface_z + t.rail_height / 2),
                              (x1 - x0, t.rail_width, t.rail_height), 'rail'))
    for sx in (-1, 1):
        result.append(Box(f'rail_{len(result)}', (sx * (a + t.rail_width / 2), 0, t.surface_z + t.rail_height / 2),
                          (t.rail_width, t.width - 2 * h, t.rail_height), 'rail'))
    for x in (-a + leg_inset[0], a - leg_inset[0]):
        for y in (-b + leg_inset[1], b - leg_inset[1]):
            result.append(Box(f'leg_{len(result)}', (x, y, (t.surface_z - t.thickness) / 2),
                              (leg_size, leg_size, t.surface_z - t.thickness), 'wood'))
    ox, oy = a + t.rail_width, b + t.rail_width
    for i, (x, y) in enumerate(t.pockets()):
        x0, x1 = max(x - h - tray_margin, -ox), min(x + h + tray_margin, ox)
        y0, y1 = max(y - h - tray_margin, -oy), min(y + h + tray_margin, oy)
        result.append(Box(f'catch_{i}', ((x0 + x1) / 2, (y0 + y1) / 2, tray_z), (x1 - x0, y1 - y0, tray_thickness), 'wood'))
    return result


def merge_cloth(box_list):
    """boxes() with the cloth cells of each row merged along x, so a rolling ball crosses no box edge in the middle of
    the table. Merged cells are renamed cloth_0.. in row order and listed first."""
    cloth = [b for b in box_list if b.material == 'cloth']
    rows = {}
    for b in cloth:
        (x, y, z), (sx, sy, sz) = b.pos, b.size
        rows.setdefault((round(y - sy / 2, 9), round(y + sy / 2, 9), z, sz), []).append([x - sx / 2, x + sx / 2])
    spans = []
    for (y0, y1, z, sz), xs in sorted(rows.items()):
        xs.sort()
        cur = xs[0]
        for x0, x1 in xs[1:]:
            if abs(x0 - cur[1]) < 1e-9:
                cur = [cur[0], x1]
            else:
                spans.append((cur, y0, y1, z, sz))
                cur = [x0, x1]
        spans.append((cur, y0, y1, z, sz))
    merged = [Box('cloth_%d' % i, ((x0 + x1) / 2, (y0 + y1) / 2, z), (x1 - x0, y1 - y0, sz), 'cloth')
              for i, ((x0, x1), y0, y1, z, sz) in enumerate(spans)]
    return merged + [b for b in box_list if b.material != 'cloth']


def table_boxes(c, merged_cloth=False):
    """Table and box list from a table config."""
    t = Table.from_config(c)
    box_list = boxes(t, **box_params(c))
    return t, merge_cloth(box_list) if merged_cloth else box_list


def extent(box):
    """(x0, x1, y0, y1, z0, z1) of a table-frame box."""
    (x, y, z), (sx, sy, sz) = box.pos, box.size
    return x - sx / 2, x + sx / 2, y - sy / 2, y + sy / 2, z - sz / 2, z + sz / 2


def attach_table(scene, t, box_list):
    """Add every box as a static collider to an Isaac Lab scene config (before the scene is built)."""
    from isaaclab.assets import AssetBaseCfg
    import isaaclab.sim as sim
    quat = (math.cos(t.yaw / 2), 0., 0., math.sin(t.yaw / 2))
    for box in box_list:
        static, dynamic, restitution, color = MATERIALS[box.material]
        setattr(scene, box.name, AssetBaseCfg(
            prim_path='{ENV_REGEX_NS}/' + box.name,
            spawn=sim.CuboidCfg(size=tuple(box.size), collision_props=sim.CollisionPropertiesCfg(collision_enabled=True),
                                physics_material_path='/World/BilliardsPhysicsMaterials/' + box.material,
                                physics_material=sim.RigidBodyMaterialCfg(static_friction=static, dynamic_friction=dynamic,
                                                                          restitution=restitution),
                                visual_material=sim.PreviewSurfaceCfg(diffuse_color=color)),
            init_state=AssetBaseCfg.InitialStateCfg(pos=t.world(box.pos), rot=quat)))
