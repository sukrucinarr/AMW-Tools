#!/usr/bin/env python3
"""
kicad-splitplane - split a KiCad power layer into one continuous zone per net.

Every via / through-hole pad of the selected power nets is a seed. The tool
partitions the layer so that

  * every net gets exactly ONE continuous copper region (connected mode), and
  * each region contains all of its net's vias and none of the other nets',
  * borders lie as far as possible from foreign copper.

It reads a .kicad_pcb file (KiCad 7-10 format), writes the zones into a copy
of the board and renders a preview image. No KiCad installation is needed.
The same code also runs as a KiCad 9+ plugin (see plugin/).

CLI
---
  pip install "shapely>=2.0" numpy scipy matplotlib
  python kicad_splitplane.py board.kicad_pcb --layer In2.Cu --nets 5V 3.3V VBUS
  python kicad_splitplane.py board.kicad_pcb --nets 5V 3.3V --json   # for scripts / agents

Library
-------
  import kicad_splitplane as sp
  result = sp.process(open("board.kicad_pcb").read(), "In2.Cu", ["5V", "3.3V"])
  result.board_text   # modified board
  result.log          # list of messages / warnings
  sp.render_png(result, "preview.png")
  sp.summary(result)  # dict: ok, zones per net, warnings

AI agents
---------
  kicad_splitplane_mcp.py is an MCP server around this library
  (pip install "kicad-splitplane[mcp]"; kicad-splitplane-mcp).

Author: Aleksandar Tuzlak - MIT License
"""
from __future__ import annotations

import argparse
import itertools
import math
import re
import sys
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from shapely import contains_xy
from shapely.affinity import rotate, translate
from shapely.errors import GEOSException
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import nearest_points, polygonize, unary_union, voronoi_diagram

__version__ = "0.8.0"


# =============================================================================
# 1. Minimal S-expression parser (.kicad_pcb is one big S-expression)
# =============================================================================
_TOKEN = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()"]+')


def parse_sexpr(text: str):
    stack, cur = [], []
    for m in _TOKEN.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(t[1:-1] if t.startswith('"') else t)
    return cur[0]


def children(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def child(node, name):
    c = children(node, name)
    return c[0] if c else None


# =============================================================================
# 2. Board data
# =============================================================================
def net_table(board) -> dict:
    """Top-level (net <num> "<name>") entries (KiCad <= 9). Empty in KiCad 10."""
    return {n[1]: n[2] for n in children(board, "net") if len(n) >= 3}


def net_name(net_node, table):
    """Handles (net 3 "+5V"), (net 3) + lookup table, and KiCad 10's (net "+5V")."""
    if net_node is None or len(net_node) < 2:
        return None
    if len(net_node) >= 3:
        return net_node[2]
    return table.get(net_node[1], net_node[1])


def _pad_abs(fp_at, pad_at):
    """Absolute pad position. KiCad: y down, positive angle = CCW on screen."""
    fx, fy = float(fp_at[1]), float(fp_at[2])
    rot = math.radians(float(fp_at[3])) if len(fp_at) > 3 else 0.0
    px, py = float(pad_at[1]), float(pad_at[2])
    return (fx + px * math.cos(rot) + py * math.sin(rot),
            fy - px * math.sin(rot) + py * math.cos(rot))


def copper_layers(board) -> list[str]:
    lay = child(board, "layers")
    return [l[1] for l in lay[1:] if isinstance(l, list) and l[1].endswith(".Cu")] if lay else []


def collect_seeds(board, layer, nets, include_smd=False):
    """(x, y, net) for every via / THT pad of `nets` that reaches `layer`.
    include_smd=True also uses SMD pads as stand-ins for vias not yet placed."""
    table, seeds = net_table(board), []
    for v in children(board, "via"):
        if "micro" in v:
            continue
        name = net_name(child(v, "net"), table)
        lay = child(v, "layers")
        through = "blind" not in v
        if name in nets and (through or (lay and (layer in lay or "*.Cu" in lay))):
            at = child(v, "at")
            seeds.append((float(at[1]), float(at[2]), name))
    for fp in children(board, "footprint"):
        fp_at = child(fp, "at")
        if fp_at is None:                                # no position in the file: cannot place its pads
            continue
        for pad in children(fp, "pad"):
            if len(pad) < 3 or pad[2] not in ("thru_hole", "smd"):
                continue
            if pad[2] == "smd" and not include_smd:
                continue
            name = net_name(child(pad, "net"), table)
            if name in nets:
                seeds.append((*_pad_abs(fp_at, child(pad, "at")), name))
    return seeds


@dataclass
class Hole:
    """Copper of a via / THT pad (or an NPTH hole, net None) that pierces the layer."""
    x: float
    y: float
    shape: object
    net: str | None

    @property
    def r(self) -> float:
        """Circumscribed radius around (x, y)."""
        return Point(self.x, self.y).hausdorff_distance(self.shape.exterior)


def _pad_shape(pad, x, y):
    """Copper outline of a pad (rect, roundrect and others as their bounding box)."""
    size = child(pad, "size")
    w, h = float(size[1]), float(size[2] if len(size) > 2 else size[1])
    kind = pad[3] if len(pad) > 3 else "circle"
    if kind == "circle":
        s = Point(0, 0).buffer(w / 2)
    elif kind == "oval" and w != h:
        d, half = min(w, h), abs(w - h) / 2
        s = LineString([(-half, 0), (half, 0)] if w > h else [(0, -half), (0, half)]).buffer(d / 2)
    else:
        s = box(-w / 2, -h / 2, w / 2, h / 2)
    at = child(pad, "at")
    # Pad angles are absolute in KiCad 6+; y points down, so negate.
    return translate(rotate(s, -float(at[3]) if len(at) > 3 else 0.0, origin=(0, 0)), x, y)


def collect_holes(board, layer) -> list[Hole]:
    """Every via, THT pad and NPTH hole on `layer`, of any net: the copper a zone
    has to keep clear of (or, for its own net, connect to)."""
    table, holes = net_table(board), []
    for v in children(board, "via"):
        lay = child(v, "layers")
        if ("micro" in v or "blind" in v) and not (lay and (layer in lay or "*.Cu" in lay)):
            continue
        at, size = child(v, "at"), child(v, "size")
        x, y = float(at[1]), float(at[2])
        holes.append(Hole(x, y, Point(x, y).buffer(float(size[1]) / 2),
                          net_name(child(v, "net"), table)))
    for fp in children(board, "footprint"):
        fp_at = child(fp, "at")
        if fp_at is None:
            continue
        for pad in children(fp, "pad"):
            if len(pad) < 4 or pad[2] not in ("thru_hole", "np_thru_hole") or child(pad, "size") is None:
                continue
            lay = child(pad, "layers")
            if pad[2] == "thru_hole" and lay and not ("*.Cu" in lay or layer in lay):
                continue
            x, y = _pad_abs(fp_at, child(pad, "at"))
            net = net_name(child(pad, "net"), table) if pad[2] == "thru_hole" else None
            holes.append(Hole(x, y, _pad_shape(pad, x, y), net))
    return holes


def seed_radii(seeds, holes, default=0.3) -> list[float]:
    """Copper radius of each seed (SMD stand-ins get the size of a small via)."""
    at = {(round(h.x, 3), round(h.y, 3), h.net): h.r for h in holes}
    return [at.get((round(x, 3), round(y, 3), n), default) for x, y, n in seeds]


def list_power_candidates(text: str) -> list[tuple[str, int, int]]:
    """Nets that look like supplies: (name, #vias/THT pads, #SMD pads), sorted."""
    pat = re.compile(r"(^[+-]?\d+(\.\d+)?V\d*$)|(^[+-]?\d+V\d+$)|VCC|VDD|VBUS|VBAT|VIN|PWR|^V[A-Z]*$", re.I)
    return [t for t in list_nets(text) if pat.search(t[0])]


def list_nets(text: str) -> list[tuple[str, int, int]]:
    """All named nets with pads/vias: (name, #vias/THT pads, #SMD pads), sorted."""
    board = parse_sexpr(text)
    table = net_table(board)
    tht, smd = defaultdict(int), defaultdict(int)
    for v in children(board, "via"):
        tht[net_name(child(v, "net"), table)] += 1
    for fp in children(board, "footprint"):
        for pad in children(fp, "pad"):
            if len(pad) < 3:
                continue
            n = net_name(child(pad, "net"), table)
            if pad[2] == "thru_hole":
                tht[n] += 1
            elif pad[2] == "smd":
                smd[n] += 1
    names = {n for n in set(tht) | set(smd)
             if n and not n.lower().startswith(("net-", "unconnected"))}
    return sorted(((n, tht[n], smd[n]) for n in names), key=lambda t: -(t[1] + t[2]))


def board_outline(board):
    """Polygon of the board from Edge.Cuts. Outlines the simple reader cannot
    close (see _outline_thorough) go to the thorough one; a board the simple
    reader handles gets exactly the outline it always got."""
    try:
        return _outline_simple(board)
    except (ValueError, TypeError):
        outline = _outline_thorough(board)
        if outline is None:
            raise ValueError("Could not build a closed board outline from Edge.Cuts.") from None
        return outline


def _outline_simple(board):
    """Polygon from Edge.Cuts (lines, rects, polys, arcs approximated by 2 chords)."""
    def xy(n):
        return float(n[1]), float(n[2])
    segs = []
    for kind in ("gr_rect", "gr_poly", "gr_line", "gr_arc"):
        for g in children(board, kind):
            if (child(g, "layer") or [None, None])[1] != "Edge.Cuts":
                continue
            if kind == "gr_rect":
                (x0, y0), (x1, y1) = xy(child(g, "start")), xy(child(g, "end"))
                return box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if kind == "gr_poly":
                return Polygon([xy(p) for p in children(child(g, "pts"), "xy")])
            if kind == "gr_line":
                segs.append(LineString([xy(child(g, "start")), xy(child(g, "end"))]))
            else:
                segs.append(LineString([xy(child(g, k)) for k in ("start", "mid", "end")]))
    polys = list(polygonize(unary_union(segs))) if segs else []
    if not polys:
        raise ValueError("Could not build a closed board outline from Edge.Cuts.")
    return max(polys, key=lambda p: p.area)


def _arc_points(start, mid, end, step=math.radians(5)):
    """Points along the arc from start through mid to end."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:                                   # the three points are in line
        return [start, end]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    a0, a1, a2 = (math.atan2(y - uy, x - ux) for x, y in (start, mid, end))
    sweep = (a2 - a0) % (2 * math.pi)
    if (a1 - a0) % (2 * math.pi) > sweep:                # mid is on the other way round
        sweep -= 2 * math.pi
    n = max(2, math.ceil(abs(sweep) / step))
    return [start] + [(ux + r * math.cos(a0 + sweep * i / n), uy + r * math.sin(a0 + sweep * i / n))
                      for i in range(1, n)] + [end]


def _edge_shapes(board, sign):
    """Everything drawn on Edge.Cuts, on the board and inside footprints, as
    (closed, points). sign: turning sense of arcs in the KiCad 5 format."""
    def on_edge(g):
        lay = child(g, "layer")
        return lay is not None and len(lay) > 1 and lay[1] == "Edge.Cuts"

    def xy(n):
        return float(n[1]), float(n[2])

    def shape(g, kind):
        if kind == "line":
            return False, [xy(child(g, "start")), xy(child(g, "end"))]
        if kind == "rect":
            (x0, y0), (x1, y1) = xy(child(g, "start")), xy(child(g, "end"))
            return True, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if kind == "poly":
            return True, [xy(q) for q in children(child(g, "pts"), "xy")]
        if kind == "circle":
            (cx, cy), (ex, ey) = xy(child(g, "center")), xy(child(g, "end"))
            r = math.hypot(ex - cx, ey - cy)
            return True, [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
                          for a in range(0, 360, 5)]
        if kind == "curve":                              # cubic Bezier
            p = [xy(q) for q in children(child(g, "pts"), "xy")]
            return False, [tuple(sum(c * q[k] for c, q in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2,
                                                                3 * t * t * (1 - t), t ** 3), p))
                                 for k in (0, 1)) for t in (i / 16 for i in range(17))]
        if child(g, "mid") is not None:                  # arc through three points (KiCad 6+)
            return False, _arc_points(*(xy(child(g, k)) for k in ("start", "mid", "end")))
        (cx, cy), (px, py) = xy(child(g, "start")), xy(child(g, "end"))   # KiCad 5: centre, start, angle
        total = sign * math.radians(float(child(g, "angle")[1]))
        n = max(2, math.ceil(abs(total) / math.radians(5)))
        return False, [(cx + (px - cx) * math.cos(total * i / n) - (py - cy) * math.sin(total * i / n),
                        cy + (px - cx) * math.sin(total * i / n) + (py - cy) * math.cos(total * i / n))
                       for i in range(n + 1)]

    shapes = []
    for owner, prefix, fp_at in ([(board, "gr_", None)]
                                 + [(fp, "fp_", child(fp, "at")) for name in ("footprint", "module")
                                    for fp in children(board, name)]):
        if prefix == "fp_" and fp_at is None:
            continue
        for kind in ("line", "rect", "poly", "circle", "curve", "arc"):
            for g in children(owner, prefix + kind):
                if not on_edge(g):
                    continue
                try:
                    closed, pts = shape(g, kind)
                except (TypeError, ValueError, IndexError):
                    continue                             # a drawing this reader does not know
                if fp_at is not None:
                    pts = [_pad_abs(fp_at, (None, x, y)) for x, y in pts]
                shapes.append((closed, pts))
    return shapes


def _outline_thorough(board):
    """Board outline for what the simple reader cannot close: line ends that
    miss each other by a little, arcs of the KiCad 5 format, circles, curves
    and outlines drawn inside a footprint. Closed shapes inside the board
    are cut out. An outline is only accepted if at least 95 % of the board's
    pads and vias lie inside it (a wrong outline is worse than none).
    None if there is no such outline."""
    from scipy.spatial import cKDTree
    copper = [(float(at[1]), float(at[2])) for at in (child(v, "at") for v in children(board, "via")) if at]
    for name in ("footprint", "module"):
        for fp in children(board, name):
            fp_at = child(fp, "at")
            if fp_at is not None:
                copper += [_pad_abs(fp_at, at) for at in (child(q, "at") for q in children(fp, "pad")) if at]
    copper = np.array(copper).reshape(-1, 2)
    for tol in (0.002, 0.02, 0.1):                       # how far line ends may miss each other
        for sign in (1, -1):
            shapes = _edge_shapes(board, sign)
            rings = [Polygon(pts).buffer(0) for closed, pts in shapes if closed and len(pts) >= 3]
            paths = [list(pts) for closed, pts in shapes if not closed and len(pts) >= 2]
            if paths:
                ends = np.array([q for pts in paths for q in (pts[0], pts[-1])])
                group = list(range(len(ends)))

                def root(i):
                    while group[i] != i:
                        group[i] = group[group[i]]
                        i = group[i]
                    return i
                for i, j in cKDTree(ends).query_pairs(tol):
                    group[root(i)] = root(j)
                roots = np.array([root(i) for i in range(len(ends))])
                for k, pts in enumerate(paths):          # ends that belong together meet in one point
                    pts[0] = tuple(ends[roots == roots[2 * k]].mean(axis=0))
                    pts[-1] = tuple(ends[roots == roots[2 * k + 1]].mean(axis=0))
                lines = [LineString(pts) for pts in paths if LineString(pts).length > 0]
                rings += [Polygon(q.exterior) for q in polygonize(unary_union(lines))] if lines else []
            rings = [q for q in rings if not q.is_empty and q.area > 1e-6]
            if not rings:
                continue
            outer = max(_parts(unary_union(rings)), key=lambda q: q.area)
            outer = Polygon(outer.exterior)
            if len(copper) and contains_xy(outer.buffer(0.5), copper[:, 0], copper[:, 1]).mean() < 0.95:
                continue
            holes = [q for q in rings if q.area < outer.area and outer.contains(q)
                     and q.distance(outer.exterior) > 1e-6]
            if holes:
                outer = max(_parts(outer.difference(unary_union(holes))), key=lambda q: q.area)
            return outer
    return None


def _on_layer(node, layer) -> bool:
    """Does an item with (layer ...) or (layers ...) lie on copper `layer`?"""
    lay = child(node, "layer") or child(node, "layers")
    names = lay[1:] if lay else []
    return (layer in names or "*.Cu" in names
            or ("F&B.Cu" in names and layer in ("F.Cu", "B.Cu")))


def keepout_areas(board, layer) -> list:
    """Keepout areas (rule areas) on `layer` that forbid copper pours, as
    polygons: on the board and inside footprints (both are stored in board
    coordinates). Keepouts that only forbid tracks, vias or pads are skipped:
    they do not stop a zone from filling."""
    zones = children(board, "zone") + [z for fp in children(board, "footprint")
                                       for z in children(fp, "zone")]
    areas = []
    for z in zones:
        ko = child(z, "keepout")
        pour = child(ko, "copperpour") if ko else None
        if not pour or pour[1] != "not_allowed" or not _on_layer(z, layer):
            continue
        shape = Polygon()
        for poly in children(z, "polygon"):
            pts = []
            for p in child(poly, "pts")[1:]:
                if p[0] == "xy":
                    pts.append((float(p[1]), float(p[2])))
                elif p[0] == "arc":  # start, mid, end: approximated by 2 chords
                    pts += [(float(child(p, k)[1]), float(child(p, k)[2])) for k in ("start", "mid", "end")]
            if len(pts) < 3:
                continue
            ring = Polygon(pts).buffer(0)
            # KiCad writes holes as further polygons after their outline.
            shape = shape.difference(ring) if shape.contains(ring) else shape.union(ring)
        if not shape.is_empty:
            areas.append(shape)
    return areas


def _parts(geom):
    return [g for g in getattr(geom, "geoms", [geom]) if not g.is_empty]


# =============================================================================
# 3a. Plain Voronoi (fast, may create islands)
# =============================================================================
def voronoi_partition(seeds, outline, gap, edge, log):
    cells = voronoi_diagram(MultiPoint([(x, y) for x, y, _ in seeds]),
                            envelope=outline.buffer(50))
    by_net = defaultdict(list)
    for cell in cells.geoms:
        for x, y, net in seeds:
            if cell.contains(Point(x, y)):
                by_net[net].append(cell)
                break
    usable = outline.buffer(-edge)
    return {n: unary_union(cs).intersection(usable).buffer(-gap / 2, join_style=2)
            for n, cs in by_net.items()}


# =============================================================================
# 3b. Connected partition: exactly ONE continuous region per net
# =============================================================================
# Step 1 "spines": per net, join all its vias by a tree of 45-degree grid paths
#   (Prim + Dijkstra). Paths keep out of other nets' vias and of spines routed
#   earlier and prefer the middle of free space (cost ~ 1/distance).
# Step 2: split the board by nearest spine, measured around (not through)
#   other nets' pads and vias. A region grown from a connected spine is itself
#   connected, so every net ends up as exactly one zone.
# Pads and vias are not points: each seed keeps a ring of its own copper, and
# every other via / pad / hole on the layer is an obstacle. Spines do not pass
# where less than min_copper of copper would fit (e.g. between header pins) and
# avoid passages narrower than min_neck.
# All routing orders of the nets are tried; the best (fewest trapped vias,
# then shortest spines) wins. A trapped via is topologically enclosed by other
# nets and has to be moved; a target position is suggested.
def connected_partition(seeds, outline, gap, edge, log, res=0.5, keepout=0.35,
                        max_orders=24, progress=None, holes=(), min_neck=1.0,
                        min_copper=0.25, ring=0.5, pretty=True, trace=None, retry=True):
    """trace (optional): called as trace(stage, data) with the intermediate
    steps, for illustrations (web/make_gif.py); it does not change the result.
    retry: if the split has warnings, grow the zones a second time, width
    first (see grow() below), and keep that split if it is better. A split
    without warnings is never touched."""
    usable = outline.buffer(-edge)
    x0, y0, x1, y1 = outline.bounds
    W, H = int(math.ceil((x1 - x0) / res)), int(math.ceil((y1 - y0) / res))
    cx = x0 + (np.arange(W) + 0.5) * res
    cy = y0 + (np.arange(H) + 0.5) * res
    XX, YY = np.meshgrid(cx, cy)
    inside = contains_xy(usable, XX, YY)

    def cell(x, y):
        return (min(H - 1, max(0, int((y - y0) / res))),
                min(W - 1, max(0, int((x - x0) / res))))

    def discs(items, extra):
        """Cells within r + extra of any (x, y, r)."""
        m = np.zeros((H, W), bool)
        for x, y, r in items:
            R = r + extra
            c0, c1 = np.searchsorted(cx, x - R), np.searchsorted(cx, x + R, "right")
            r0, r1 = np.searchsorted(cy, y - R), np.searchsorted(cy, y + R, "right")
            m[r0:r1, c0:c1] |= (XX[r0:r1, c0:c1] - x) ** 2 + (YY[r0:r1, c0:c1] - y) ** 2 <= R * R
        return m

    nets = sorted({n for *_, n in seeds})
    clear = gap / 2
    radii = seed_radii(seeds, holes)
    pads = {n: [(x, y, r) for (x, y, m), r in zip(seeds, radii) if m == n] for n in nets}
    seed_cells = {n: sorted({cell(x, y) for x, y, _ in pads[n]}) for n in nets}
    other = [(h.x, h.y, h.r) for h in holes if h.net not in nets]
    core = discs(other, clear)                            # no zone copper at all
    hard_other = discs(other, clear + min_copper)         # too narrow for copper
    narrow_other = discs(other, clear + min_neck / 2)     # copper, but a neck
    own = {n: discs(pads[n], 0) for n in nets}
    hard_seed = {n: discs([p for m in nets if m != n for p in pads[m]], gap + keepout) for n in nets}
    narrow_seed = {n: discs([p for m in nets if m != n for p in pads[m]], gap + min_neck / 2)
                   for n in nets}
    block_r = (gap + keepout) / res
    narrow_r = (gap + min_neck) / res
    idx = np.arange(H * W).reshape(H, W)
    steps = [(0, 1, 1.0), (1, 0, 1.0), (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2))]

    def grid_graph(free, cost):
        rows, cols, w = [], [], []
        for dr, dc, L in steps:
            a = idx[max(0, -dr):H - max(0, dr), max(0, -dc):W - max(0, dc)].ravel()
            b = idx[max(0, dr):, max(0, dc):][:H - abs(dr), :W - abs(dc)].ravel()
            ok = free.flat[a] & free.flat[b]
            a, b = a[ok], b[ok]
            rows.append(a)
            cols.append(b)
            w.append(L * (cost.flat[a] + cost.flat[b]) / 2)
        return coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))),
                          shape=(H * W, H * W)).tocsr()

    def route_net(net, blocked, cost, rec=None):
        free = inside & ~blocked | own[net]
        for r, c in seed_cells[net]:
            free[r, c] = True
        g = grid_graph(free, cost)
        targets = [r * W + c for r, c in seed_cells[net]]
        tree, todo, failed, total = {targets[0]}, set(targets[1:]), [], 0.0
        spine = np.zeros((H, W), bool)
        spine.flat[targets[0]] = True
        while todo:
            dist, pred, _ = dijkstra(g, directed=False, indices=list(tree),
                                     min_only=True, return_predecessors=True)
            reach = [t for t in todo if np.isfinite(dist[t])]
            if not reach:
                failed += list(todo)
                break
            t = min(reach, key=lambda k: dist[k])
            total += dist[t]
            if rec is not None:
                rec.append({"dist": dist.reshape(H, W).astype(np.float32), "target": t, "path": []})
            while t >= 0 and t not in tree:
                tree.add(t)
                spine.flat[t] = True
                if rec is not None:
                    rec[-1]["path"].append(t)
                t = pred[t]
            todo -= tree
        return spine, failed, total

    corridor = (min_neck + gap) / 2 + res / 2             # half-width grow(width_first) keeps for a net
    across = int((min_neck + gap) / res + 1e-9) + 1       # cells a passage needs for more than min_neck of copper
    patch = np.ones((across, across), bool)
    if across >= 4:                                       # rounded, so diagonal passages count too
        patch[0, 0] = patch[0, -1] = patch[-1, 0] = patch[-1, -1] = False
    theirs = {}

    def attempt(order, rec=None, wide=False):
        """wide: paths also prefer passages that are wide enough for a zone of
        min_neck: more cells across than min_neck plus the gap, between
        whatever limits them (the board edge, other nets' ground around their
        pads, the corridors of paths routed earlier, other copper). This is
        the thickness condition of the problem (docs/split-plane-problem.md),
        as a preference like `narrow`, not a ban."""
        spines, failed, total = {}, [], 0.0
        for net in order:
            foreign = np.zeros((H, W), bool)
            for m in nets:
                if m != net:
                    for r, c in seed_cells[m]:
                        foreign[r, c] = True
            for sp in spines.values():
                foreign |= sp
            d = ndimage.distance_transform_edt(~foreign)
            blocked = (d <= block_r) | hard_seed[net] | hard_other
            narrow = (d <= narrow_r) | narrow_seed[net] | narrow_other
            tight = 0.0
            if wide:
                if net not in theirs:
                    theirs[net] = discs([p for m in nets if m != net for p in pads[m]], gap + 0.71 * res)
                taken = ~inside | core | theirs[net]
                if spines:
                    earlier = np.zeros((H, W), bool)
                    for sp in spines.values():
                        earlier |= sp
                    taken |= ndimage.distance_transform_edt(~earlier) * res <= corridor
                # A passage is wide enough if a patch of `across` cells fits in
                # it (opening), and the path should not hug its side, or the
                # corridor around it is cut off there. A plane fills the layer
                # whatever the path's length, so a long way round at full width
                # beats a short squeeze: a high price.
                tight = 50.0 * (~ndimage.binary_opening(~taken, structure=patch)
                                | (ndimage.distance_transform_edt(~taken) * res < corridor))
            steps_ = [] if rec is not None else None
            sp, f, t = route_net(net, blocked, 1.0 + 4.0 / np.maximum(d, 0.5) + 8.0 * narrow + tight, steps_)
            if rec is not None:
                rec[net] = {"blocked": blocked, "steps": steps_, "start": seed_cells[net][0]}
            spines[net] = sp
            total += t
            failed += [(net, divmod(k, W)) for k in f]
        return spines, failed, total

    orders = list(itertools.permutations(nets))
    if len(orders) > max_orders:
        import random
        random.Random(0).shuffle(orders)
        orders = orders[:max_orders]
    def route(wide=False):
        """The order of the nets with the fewest trapped vias, then the cheapest paths."""
        best = None
        for i, order in enumerate(orders):
            if progress:
                progress(i, len(orders))
            r = attempt(order, wide=wide)
            key = (len(r[1]), r[2])
            if best is None or key < best[0]:
                best = (key, order, r)
            if key[0] == 0 and len(nets) > 4:
                break
        return best[1], best[2][0], best[2][1]

    order, spines, failed = route()
    log.append(f"routing order: {' -> '.join(order)}")
    if trace:
        rec = {}
        attempt(order, rec)  # the winning order once more, recording each search
        trace("routing", {"grid": (x0, y0, res, H, W), "inside": inside, "order": order,
                          "nets": rec, "spines": spines})

    keep = {n: [Point(x, y).buffer(r + clear) for x, y, r in pads[n]] for n in nets}

    def grow(width_first, spines, failed):
        """Zones from the spines. Usual way: every cell goes to the nearest
        spine or pad ring, so a border lies halfway between two nets.
        width_first (after Liang et al., IEEE TCAD 2026: the skeleton stays
        with its net, and space goes first to the net that needs it): each net
        first keeps a corridor around its spines that is wide enough for
        min_neck once the gap is pulled back, and only the rest is shared
        halfway. The ground another net needs around its own pads stays off
        limits. Smoothing may then not cut a zone into more pieces."""
        srcs = np.zeros((H, W), bool)
        owner = np.full((H, W), -1)
        for i, n in enumerate(nets):
            srcs |= spines[n]
            owner[spines[n]] = i
        for n, (r, c) in failed:
            srcs[r, c] = True
            owner[r, c] = nets.index(n)
        if width_first:
            half = corridor                              # (min_neck + gap) / 2, and half a cell for the grid
            dist = np.stack([ndimage.distance_transform_edt(~spines[n]) * res for n in nets])
            two = np.sort(dist, axis=0)[:2]
            mine = dist.argmin(axis=0)
            free = inside & ~core & ~srcs & (two[1] - two[0] > 1e-9)   # not where two spines are equally near
            for i, n in enumerate(nets):
                theirs = discs([q for m in nets if m != n for q in pads[m]], gap + 0.71 * res)
                want = (dist[i] <= half) & (mine == i) & free & ~theirs
                # only what hangs on the spine (not a patch behind another net's pad)
                parts, _ = ndimage.label(want | spines[n], structure=np.ones((3, 3)))
                want &= np.isin(parts, np.unique(parts[spines[n]]))
                srcs |= want
                owner[want] = i
        # Every pad / via keeps a ring of its own net (where two rings overlap the
        # pads are too close for either; leave those cells to the split below).
        rings = np.zeros((H, W), int)
        ring_owner = np.full((H, W), -1)
        for i, n in enumerate(nets):
            m = discs(pads[n], clear + ring) & ~srcs
            rings += m
            ring_owner[m] = i
        m = rings == 1
        srcs |= m
        owner[m] = ring_owner[m]

        # Nearest source measured around the other nets' pads and vias, so a region
        # does not reach across a row of them through gaps copper cannot fill.
        _, (ir, ic) = ndimage.distance_transform_edt(~srcs, return_indices=True)
        label = owner[ir, ic]
        g = grid_graph((inside & ~core) | srcs, np.ones((H, W)))
        gdist, _, nearest = dijkstra(g, directed=False, indices=np.flatnonzero(srcs),
                                     min_only=True, return_predecessors=True)
        reached = nearest >= 0
        label.flat[reached] = owner.flat[nearest[reached]]
        if trace and not width_first:
            trace("split", {"nets": nets, "srcs": srcs, "label": label.copy(),
                            "dist": gdist.reshape(H, W), "inside": inside})

        cells = {}
        for i, n in enumerate(nets):
            m = label == i
            boxes = []
            for r in range(H):
                run = np.flatnonzero(np.diff(np.r_[0, m[r].astype(np.int8), 0]))
                for a, b in zip(run[::2], run[1::2]):
                    boxes.append(box(x0 + a * res, y0 + r * res, x0 + b * res, y0 + (r + 1) * res))
            cells[n] = unary_union(boxes)
        zones = tidy(cells, usable, gap, keep, holes, min_neck,
                     [16 * res, 12 * res, 8 * res, 4 * res, 2 * res] if pretty else [], whole=width_first)
        if trace and not width_first:
            trace("tidy", {"raw": {n: c.intersection(usable) for n, c in cells.items()}, "regions": zones})
        return zones

    def worst(zones, lines):
        """How bad a split is: (vias and pads not on the main piece of their
        net's copper, warnings that break a zone, thin necks). Smaller is better."""
        loose = 0
        for n in nets:
            pieces = simulate_fill(zones[n], n, holes, gap / 2, seeds=seeds) if holes else _parts(zones[n])
            on = defaultdict(int)
            for x, y, m in seeds:
                if m == n and pieces:
                    p = Point(x, y)
                    i = min(range(len(pieces)), key=lambda i: pieces[i].distance(p))
                    if pieces[i].distance(p) <= _seed_reach(x, y, n, holes, 0.5):
                        on[i] += 1
            loose += sum(m == n for *_, m in seeds) - max(on.values(), default=0)
        bad = [l for l in lines if l.startswith("!")]
        return loose, sum("neck" not in l for l in bad), sum("neck" in l for l in bad)

    regions = grow(False, spines, failed)
    first = []
    if retry and not check(regions, seeds, min_neck, first, holes, gap):
        # Two more attempts, each kept only if it checks out better than what
        # there is: the same paths with the zones grown width first, then the
        # paths routed again with a wider berth and grown width first. Routing
        # again takes as long as the first time, so on a large board (orders x
        # vias x grid cells; roughly half a minute of routing) only the order
        # found the first time is routed again. A size, not a time, so that a
        # board gives the same result on every machine.
        try:
            start = best_so_far = worst(regions, first)
        except Exception:                                # cannot compare: the usual split stands
            start = None
        note = None
        for wide in ((False, True) if start is not None else ()):
            try:
                if not wide:
                    sp2, failed2 = spines, failed
                elif len(orders) * len(seeds) * H * W <= 60e6:
                    sp2, failed2 = route(wide=True)[1:]
                else:
                    sp2, failed2 = attempt(order, wide=True)[:2]
                again, lines = grow(True, sp2, failed2), []
                check(again, seeds, min_neck, lines, holes, gap)
                score = worst(again, lines)
            except Exception:                            # what there is stands
                continue
            if trace:
                trace("retry", {"wide": wide, "spines": sp2, "regions": again, "warnings": lines})
            if score < best_so_far:
                regions, failed, best_so_far = again, failed2, score
                note = ("paths routed again with a wider berth, zones grown width first" if wide
                        else "zones grown width first")
            if best_so_far == (0, 0, 0):
                break
        if note:
            log.append(f"{note} ({sum(start[1:])} warning(s) with the usual halfway borders)")

    for n, (r, c) in failed:
        p = Point(cx[c], cy[r])
        main = max(_parts(regions[n]), key=lambda q: q.area).buffer(-0.6)
        msg = f"! {n}: via at ({p.x:.2f}, {p.y:.2f}) is trapped by other nets"
        if not main.is_empty:
            q = nearest_points(main, p)[0]
            msg += f" -> move it to ~({q.x:.2f}, {q.y:.2f}) ({p.distance(q):.1f} mm fanout)"
        log.append(msg)
    return regions


# =============================================================================
# 3c. Clean outlines: smooth borders with 0 / 45 / 90 degree edges
# =============================================================================
# The grid gives staircase borders. Neighbouring regions share their borders
# (a polygon coverage), so they are simplified together (shapely's
# coverage_simplify keeps shared borders identical) and every segment is then
# bent into a straight + 45-degree pair, like a hand-drawn plane. Each
# simplification level is only used if it keeps every pad ring, the gap
# between zones and the connectivity at least as good as the raw grid.
def _octilinear_ring(coords):
    out = [coords[0]]
    for a, b in zip(coords[:-1], coords[1:]):
        dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
        if dx > 1e-6 and dy > 1e-6 and abs(dx - dy) > 1e-6:
            # Bend from the lexicographically smaller end, so both zones that
            # share this segment get the same corner.
            p, q = (a, b) if a < b else (b, a)
            d = min(dx, dy)
            out.append((p[0] + math.copysign(d, q[0] - p[0]), p[1] + math.copysign(d, q[1] - p[1])))
        out.append(b)
    return out


def _polygons(geom):
    return unary_union([g for g in getattr(geom, "geoms", [geom]) if g.geom_type in ("Polygon", "MultiPolygon")])


def _octilinear(geom):
    from shapely import make_valid
    return _polygons(make_valid(unary_union([
        Polygon(_octilinear_ring(list(p.exterior.coords)),
                [_octilinear_ring(list(i.coords)) for i in p.interiors]) for p in _parts(geom)])))


def _defects(regions, keep, holes, gap, min_neck):
    """Count what makes a split worse: islands, pad rings not covered, zones over
    another net's pad, zones closer than the gap, thin necks."""
    n = 0
    for net, r in regions.items():
        parts = _parts(r)
        n += len(parts) - 1
        n += sum(not r.contains(k) for k in keep.get(net, []))
        n += sum(1 for h in holes if h.net in regions and h.net != net
                 and r.intersects(h.shape.buffer(gap / 2)))
        if min_neck:
            copper = unary_union(simulate_fill(r, net, holes, gap / 2)) if holes else r
            n += len(_parts(copper.buffer(-min_neck / 2).buffer(min_neck / 2))) > len(_parts(copper))
    nets = sorted(regions)
    n += sum(regions[a].distance(regions[b]) < gap * 0.9
             for i, a in enumerate(nets) for b in nets[i + 1:])
    return n


def _octagon(p, r):
    """Octagon around p with 0 / 45 / 90 degree edges, enclosing the circle of radius r."""
    R = r / math.cos(math.pi / 8)
    return Polygon([(p.x + R * math.cos(a), p.y + R * math.sin(a))
                    for a in (math.pi / 8 + k * math.pi / 4 for k in range(8))])


def _bad_spots(regions, keep, holes, gap):
    """Pads whose ring a zone border cuts, and other nets' pads a zone covers."""
    spots = [k.centroid for net, rings in keep.items() for k in rings if not regions[net].contains(k)]
    spots += [Point(h.x, h.y) for net, r in regions.items() for h in holes
              if h.net in regions and h.net != net and r.intersects(h.shape.buffer(gap / 2))]
    return spots


def _clean_cover(cover, keep, zone=None, thin=0.4):
    """Hand pieces of a partition that hold none of their net's pads, and (within
    `zone`) spikes thinner than 2*thin, to the neighbour they share the longest
    border with. Such slivers appear where smooth and exact borders meet."""
    out, loose = {}, []
    for n, g in cover.items():
        rings = keep.get(n, [])
        if zone is not None and not zone.is_empty:
            body = g.buffer(-thin, join_style=2).buffer(thin, join_style=2)
            spikes = g.intersection(zone).difference(body)
            g = _polygons(g.difference(spikes))
            loose += [(p, n) for p in _parts(_polygons(spikes)) if p.area > 1e-6]
        good = [p for p in _parts(g) if any(p.intersects(k) for k in rings)]
        loose += [(p, None) for p in _parts(g) if not any(p.intersects(k) for k in rings)]
        out[n] = unary_union(good) if good else Polygon()
    for q, was in sorted(loose, key=lambda t: t[0].area):
        edge = q.exterior.buffer(1e-3)
        touch = {n: edge.intersection(out[n]).area for n in out if n != was}
        best = max(touch, key=touch.get, default=None)
        if best is not None and touch[best] > 0:
            out[best] = _polygons(out[best].union(q.buffer(1e-6, join_style=2)))
        elif was is not None:
            out[was] = _polygons(out[was].union(q.buffer(1e-6, join_style=2)))
    # Close zero-width slits where two borders met (they would open up when
    # the zone is shrunk by half the gap).
    return {n: _polygons(g.buffer(0.01, join_style=2).buffer(-0.01, join_style=2)) for n, g in out.items()}


def tidy(cells, usable, gap, keep, holes=(), min_neck=1.0, tolerances=(), patch=3.0, whole=False):
    """Zones from grid regions: smoothed and octilinear where that does no harm.
    Around pads where the smooth border would be worse, the exact grid border
    is kept (within `patch` mm); both are partitions, so the gap stays intact.
    whole=True: a smoothed outline is also refused if it has more pieces than
    the exact one."""
    def shrink(polys):
        return {n: _polygons(g.intersection(usable).buffer(-gap / 2, join_style=2))
                for n, g in polys.items()}

    nets = list(cells)
    exact = {n: cells[n].simplify(0.01) for n in nets}
    raw = shrink(exact)
    if not tolerances:
        return raw
    try:
        from shapely import coverage_simplify
    except ImportError:  # shapely < 2.1
        return raw
    limit = _defects(raw, keep, holes, gap, min_neck)
    pieces = sum(len(_parts(g)) for g in raw.values())
    for tol in tolerances:
        try:
            simple = coverage_simplify([cells[n] for n in nets], tolerance=tol, simplify_boundary=False)
            cover = {n: _octilinear(g) for n, g in zip(nets, simple)}
            area = Polygon()
            for _ in range(3):
                cover = _clean_cover(cover, keep)
                cand = shrink(cover)
                spots = [p for p in _bad_spots(cand, keep, holes, gap) if not area.contains(p)]
                if not spots:
                    break
                area = area.union(unary_union([_octagon(p, patch) for p in spots]))
                cover = {n: _polygons(cover[n].difference(area).union(exact[n].intersection(area)))
                         for n in nets}
            cand = shrink(_clean_cover(cover, keep, area.buffer(1.0)))
            if _defects(cand, keep, holes, gap, min_neck) <= limit and (
                    not whole or sum(len(_parts(g)) for g in cand.values()) <= pieces):
                return cand
        except GEOSException:
            # A smoothed outline can come out degenerate (typically around a
            # trapped via) and fail inside GEOS. Then this level is not used;
            # the exact grid outline below is always available.
            continue
    return raw


# =============================================================================
# 4. Checks and output
# =============================================================================
def simulate_fill(region, net, holes, clear, thermal_gap=0.5, seeds=()):
    """Roughly what KiCad fills: the zone minus clearance around every other
    net's via / pad / hole, without islands that touch none of the net's pads.
    Seeds without a hole (SMD stand-ins for vias still to be placed) count as pads."""
    foreign = unary_union([h.shape.buffer(clear) for h in holes if h.net != net])
    fill = region.difference(foreign) if not foreign.is_empty else region
    pads = [h.shape.buffer(thermal_gap + 0.1) for h in holes if h.net == net]
    pads += [Point(x, y).buffer(0.3 + thermal_gap + 0.1) for x, y, n in seeds if n == net]
    return [p for p in _parts(fill) if any(p.intersects(q) for q in pads)] if pads else _parts(fill)


def check(regions, seeds, min_neck, log, holes=(), gap=0.5, thermal_gap=0.5):
    ok = True
    for net, r in sorted(regions.items()):
        parts = _parts(r)
        if len(parts) > 1:
            ok = False
            log.append(f"! {net}: split into {len(parts)} islands on this layer")
        copper = r
        if holes:
            for h in holes:
                if h.net in regions and h.net != net and r.intersects(h.shape.buffer(gap / 2)):
                    ok = False
                    log.append(f"! {net}: zone runs over a {h.net} pad/via at ({h.x:.2f}, {h.y:.2f})")
            filled = simulate_fill(r, net, holes, gap / 2, thermal_gap, seeds)
            copper = unary_union(filled)
            if len(filled) > len(parts):
                ok = False
                log.append(f"! {net}: other nets' pads/vias cut the copper into {len(filled)} pieces"
                           " (e.g. no room between header pins)")
            for x, y, n in seeds:
                if n == net and copper.distance(Point(x, y)) > _seed_reach(x, y, net, holes, thermal_gap):
                    ok = False
                    log.append(f"! {net}: pad/via at ({x:.2f}, {y:.2f}) is not connected to its zone")
        if min_neck and not copper.is_empty:
            opened = copper.buffer(-min_neck / 2).buffer(min_neck / 2)
            if len(_parts(opened)) > len(_parts(copper)):
                ok = False
                log.append(f"! {net}: has a neck narrower than {min_neck} mm")
    if ok:
        log.append("OK: one connected zone per net, no thin necks")
    return ok


def _seed_reach(x, y, net, holes, thermal_gap):
    """How far zone copper may be from a seed centre and still connect via spokes."""
    p = Point(x, y)
    pad = next((h for h in holes if h.net == net and h.shape.contains(p)), None)
    return (pad.r if pad else 0.3) + thermal_gap + 0.05


# =============================================================================
# 4b. Current capacity (optional): is each zone wide enough for its current?
# =============================================================================
# Only a check: it does not change the zones. For every net with a current,
# the width a trace needs for it comes from IPC-2221, and the zone is tested
# for it: all of the net's vias and pads have to hang on one piece of copper
# that is at least that wide. Thinner copper counts as the last millimetre to
# a via, never as the connection between two wide pieces. A plane spreads heat
# better than the single trace IPC-2221 describes, so the width is on the safe
# side.
def width_for_current(amps, copper_um=35.0, temp_rise=10.0, inner=True):
    """Trace width [mm] for `amps` at `temp_rise` [K] over ambient, after
    IPC-2221: I = k * dT^0.44 * A^0.725 with the cross-section A in mil^2,
    k = 0.024 on inner layers and 0.048 on outer ones."""
    area = (amps / ((0.024 if inner else 0.048) * temp_rise ** 0.44)) ** (1 / 0.725)   # mil^2
    return area / (copper_um / 25.4) * 0.0254


def copper_thickness(board, layer):
    """Copper thickness of `layer` [um] from the board's stackup; None if the
    file does not give one."""
    stackup = child(child(board, "setup") or [], "stackup") or []
    for entry in children(stackup, "layer"):
        if len(entry) > 1 and entry[1] == layer and child(entry, "thickness"):
            return float(child(entry, "thickness")[1]) * 1000
    return None


def parse_currents(items) -> dict:
    """{net: amps} from "NET=AMPS" strings (or one string with commas / blanks
    between them). Raises ValueError with a message for the user."""
    if isinstance(items, str):
        items = items.replace(",", " ").split()
    out = {}
    for item in items or []:
        net, sep, amps = item.rpartition("=")
        try:
            out[net.strip()] = float(amps)
        except ValueError:
            sep = ""
        if not sep or not net.strip() or not out.get(net.strip(), 0) > 0:
            raise ValueError(f"Current '{item}': write NET=AMPS with a current above 0, e.g. +5V=2.5")
    return out


def _joined_at_width(copper, pads, w, stub=1.0):
    """Do all pads [(point, reach)] hang on one piece of `copper` that is at
    least w wide? A pad may sit on thinner copper if a wide piece begins
    within `stub` mm of it. (With a fixed stub the answer can only turn from
    yes to no as w grows, which the search in check_currents relies on.)"""
    core = [c for c in _parts(copper.buffer(-w / 2).buffer(w / 2)) if c.area > 1e-6]
    common = None
    for p, reach in pads:
        on = {i for i, c in enumerate(core) if c.distance(p) <= reach + stub}
        common = on if common is None else common & on
        if not common:
            return False
    return True


def check_currents(regions, seeds, currents, log, holes=(), gap=0.5, thermal_gap=0.5,
                   copper_um=35.0, temp_rise=10.0, inner=True) -> dict:
    """{net: {amps, needs_mm, narrowest_mm, ok}} for the nets in `currents`,
    with one log line each ("! ..." where the zone is too narrow).
    narrowest_mm is None where the zone is wide enough."""
    basis = f"IPC-2221: {'inner' if inner else 'outer'} layer, {copper_um:g} um copper, {temp_rise:g} K rise"
    out = {}
    for net, amps in currents.items():
        need = width_for_current(amps, copper_um, temp_rise, inner)
        r = regions[net]
        copper = unary_union(simulate_fill(r, net, holes, gap / 2, thermal_gap, seeds)) if holes else r
        pads = [(Point(x, y), _seed_reach(x, y, net, holes, thermal_gap)) for x, y, n in seeds if n == net]
        narrow = None
        if not _joined_at_width(copper, pads, need):
            lo, hi = 0.0, need                           # widest width that still joins all pads
            for _ in range(8):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if _joined_at_width(copper, pads, mid) else (lo, mid)
            narrow = round(lo, 2)
        out[net] = {"amps": amps, "needs_mm": round(need, 2), "narrowest_mm": narrow, "ok": narrow is None}
        if narrow is None:
            log.append(f"{net}: {amps:g} A needs {need:.2f} mm ({basis}); the zone is at least that wide "
                       "between its vias")
        elif narrow > 0:
            log.append(f"! {net}: {amps:g} A needs {need:.2f} mm ({basis}), but between its vias the zone "
                       f"narrows to about {narrow:.2f} mm")
        else:
            log.append(f"! {net}: {amps:g} A needs {need:.2f} mm ({basis}), but its vias are not on one "
                       "piece of copper")
    return out


def strip_old_zones(text, layer, nets):
    """Remove existing zones of `nets` on `layer` (returns new text, count)."""
    out, i, removed = [], 0, 0
    for m in re.finditer(r"\(zone\b", text):
        if m.start() < i:
            continue
        depth, j = 0, m.start()
        while True:
            ch = text[j]
            if ch == '"':
                j = text.index('"', j + 1)
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        z = parse_sexpr(text[m.start():j + 1])
        lay = child(z, "layer")
        if lay and lay[1] == layer and net_name(child(z, "net"), {}) in nets:
            out.append(text[i:m.start()])
            i = j + 1
            removed += 1
    out.append(text[i:])
    return "".join(out), removed


def _zone_sexpr(poly, net, layer, table, gap, prio):
    num = next((k for k, v in table.items() if v == net), None)
    net_tok = f'(net {num}) (net_name "{net}")' if num is not None else f'(net "{net}")'
    pts = " ".join(f"(xy {x:.4f} {y:.4f})" for x, y in list(poly.exterior.coords)[:-1])
    return (f'\t(zone {net_tok} (layer "{layer}") (uuid "{uuid.uuid4()}")\n'
            f'\t\t(name "splitplane_{net}") (priority {prio}) (hatch edge 0.5)\n'
            f'\t\t(connect_pads yes (clearance {gap / 2:.3f}))\n'
            f'\t\t(min_thickness 0.25) (filled_areas_thickness no)\n'
            f'\t\t(fill (thermal_gap 0.5) (thermal_bridge_width 0.5))\n'
            f'\t\t(polygon (pts {pts}))\n\t)\n')


def zone_parts(regions):
    """[(polygon, net, priority)] to write as zones. Holes are not written;
    smaller zones get higher priority so that an island enclosed by a bigger
    zone always wins the fill."""
    parts = [(p, n) for n, r in regions.items() for p in _parts(r) if p.area > 0.01]
    parts.sort(key=lambda t: t[0].area, reverse=True)
    return [(p.simplify(0.05), n, k) for k, (p, n) in enumerate(parts)]


def insert_zones(text, regions, layer, table, gap):
    zones = "".join(_zone_sexpr(p, n, layer, table, gap, k) for p, n, k in zone_parts(regions))
    end = text.rstrip().rfind(")")
    return text[:end] + zones + ")\n"


@dataclass
class Result:
    board_text: str
    regions: dict
    seeds: list
    outline: object
    layer: str
    ok: bool
    log: list = field(default_factory=list)
    holes: list = field(default_factory=list)
    params: dict = field(default_factory=dict)  # gap, edge, ... as used
    keepouts: list | None = None                 # None: keepouts not used
    currents: dict | None = None                 # None: no currents given (see check_currents)


def compute(text, layer, nets, gap=0.5, edge=0.5, min_neck=1.0, res=0.5,
            include_smd=False, plain=False, progress=None, smooth=True, keepouts=False,
            currents=None, copper_um=None, temp_rise=10.0, retry=True) -> Result:
    """Partition only; result.board_text is None. Raises ValueError on unusable input.
    retry=False: never grow the zones a second time (see connected_partition).
    keepouts=True leaves the layer's copper-pour keepout areas free: they are
    cut out of the board outline before partitioning.
    currents={net: amps} also checks that each of those zones is wide enough
    for its current (see check_currents); the zones themselves do not change.
    copper_um: copper thickness of the layer, by default from the board's
    stackup, else 35."""
    log = []
    nets = list(dict.fromkeys(nets))
    if len(nets) < 2:
        raise ValueError("Select at least two nets.")
    currents = dict(currents or {})
    unknown = [n for n in currents if n not in nets]
    if unknown:
        raise ValueError(f"A current is given for {', '.join(unknown)}, which is not among the nets to split.")
    if any(not a > 0 for a in currents.values()) or not temp_rise > 0 or (copper_um is not None and not copper_um > 0):
        raise ValueError("Currents, copper thickness and temperature rise have to be above 0.")
    board = parse_sexpr(text)
    if layer not in copper_layers(board):
        raise ValueError(f"Layer {layer} not in board ({', '.join(copper_layers(board))}).")
    seeds = collect_seeds(board, layer, set(nets), include_smd)
    counts = {n: sum(s[2] == n for s in seeds) for n in nets}
    log.append(f"{len(seeds)} seeds on {layer}: " + ", ".join(f"{n}={c}" for n, c in counts.items()))
    missing = [n for n, c in counts.items() if c == 0]
    if missing:
        hint = "" if include_smd else " (no vias yet? try 'use SMD pads as stand-in vias')"
        raise ValueError(f"No vias/THT pads found for: {', '.join(missing)}{hint}")
    outline = board_outline(board)
    holes = collect_holes(board, layer)
    area, areas = outline, None
    if keepouts:
        areas = [a for a in keepout_areas(board, layer) if a.intersects(outline)]
        if areas:
            area = _polygons(outline.difference(unary_union(areas)))
        log.append(f"{len(areas)} keepout area(s) on {layer} left free")
        blocked = unary_union(areas) if areas else Polygon()
        for x, y, n in seeds:
            if blocked.contains(Point(x, y)):
                log.append(f"! {n}: via/pad at ({x:.2f}, {y:.2f}) lies in a keepout area")
    if plain:
        regions = voronoi_partition(seeds, area, gap, edge, log)
    else:
        regions = connected_partition(seeds, area, gap, edge, log, res=res, progress=progress,
                                      holes=holes, min_neck=min_neck, pretty=smooth, retry=retry)
    ok = check(regions, seeds, min_neck, log, holes, gap) and not any(
        l.startswith("!") and "keepout" in l for l in log)
    params = {"gap": gap, "edge": edge, "min_neck": min_neck, "res": res,
              "include_smd": include_smd, "plain": plain, "smooth": smooth}
    checked = None
    if currents:
        um = copper_um or copper_thickness(board, layer) or 35.0
        checked = check_currents(regions, seeds, currents, log, holes, gap, copper_um=um,
                                 temp_rise=temp_rise, inner=layer not in ("F.Cu", "B.Cu"))
        ok = ok and all(c["ok"] for c in checked.values())
        params.update(copper_um=um, temp_rise=temp_rise)
    return Result(None, regions, seeds, outline, layer, ok, log, holes, params, areas, checked)


def process(text, layer, nets, gap=0.5, edge=0.5, min_neck=1.0, res=0.5,
            include_smd=False, plain=False, keep_old=False, progress=None, smooth=True,
            keepouts=False, currents=None, copper_um=None, temp_rise=10.0, retry=True) -> Result:
    """Full pipeline on board text: compute() + write the zones into the text."""
    r = compute(text, layer, nets, gap, edge, min_neck, res, include_smd, plain, progress, smooth,
                keepouts, currents, copper_um, temp_rise, retry)
    if not keep_old:
        text, n_old = strip_old_zones(text, layer, set(nets))
        if n_old:
            r.log.append(f"removed {n_old} existing zone(s) of these nets on {layer}")
    r.board_text = insert_zones(text, r.regions, layer, net_table(parse_sexpr(text)), gap)
    return r


def summary(result: Result) -> dict:
    """Machine-readable result (for scripts and AI agents):
    ok, layer, nets, zones {net: {parts, area_mm2, seeds}}, warnings, log.
    warnings are the log lines that start with "!" (without the "! ")."""
    return {
        "ok": bool(result.ok),
        "layer": result.layer,
        "nets": sorted(result.regions),
        "zones": {n: {"parts": len(_parts(r)),
                      "area_mm2": round(r.area, 2),
                      "seeds": sum(s[2] == n for s in result.seeds)}
                  for n, r in sorted(result.regions.items())},
        "warnings": [line[1:].strip() for line in result.log if line.startswith("!")],
        "log": list(result.log),
        # only when asked for, so the default output stays as before
        **({"keepouts": len(result.keepouts)} if result.keepouts is not None else {}),
        **({"currents": result.currents} if result.currents is not None else {}),
    }


PALETTE = ["#2a6fdb", "#e8833a", "#3aa856", "#d64545", "#8a5cc7", "#c2a12b", "#2ab3b3", "#c25599"]


def render_png(result: Result, path_or_buffer, title=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 6))
    draw(result, ax, title)
    fig.tight_layout()
    fig.savefig(path_or_buffer, dpi=130, format="png")
    plt.close(fig)


def net_colors(nets) -> dict:
    """{net: '#rrggbb'}, the same colours as the preview."""
    return {n: PALETTE[i % len(PALETTE)] for i, n in enumerate(sorted(nets))}


def write_project(board_path, out_path, nets, colors=True) -> list[str]:
    """Copy the board's .kicad_pro / .kicad_prl next to `out_path`, so the new
    board keeps the project's design rules. With `colors`, every net gets its
    preview colour and KiCad shows net colours on zones (not only ratsnest).
    KiCad reads these files when it opens the board, so the board must not be
    open in KiCad at the same time."""
    import json
    import os
    src, dst = (re.sub(r"\.kicad_pcb$", "", p) for p in (board_path, out_path))
    written = []
    for ext in (".kicad_pro", ".kicad_prl"):
        data = json.load(open(src + ext, encoding="utf-8")) if os.path.exists(src + ext) else {}
        if not data and not colors:
            continue
        if ext == ".kicad_pro":
            data.setdefault("meta", {})["filename"] = os.path.basename(dst + ext)
            if colors:
                ns = data.setdefault("net_settings", {})
                ns["net_colors"] = dict(ns.get("net_colors") or {})
                for n, c in net_colors(nets).items():
                    ns["net_colors"][n] = "rgb({}, {}, {})".format(*(int(c[k:k + 2], 16) for k in (1, 3, 5)))
        elif colors:
            data.setdefault("board", {})["net_color_mode"] = 0  # 0 = all, 1 = ratsnest only
        with open(dst + ext, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        written.append(dst + ext)
    return written


def _pattern_match(pattern, name) -> bool:
    """KiCad net class patterns: wildcards (* and ?) or a regular expression,
    matched against the whole net name, ignoring case."""
    wild = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern)
    if re.fullmatch(wild, name, re.I):
        return True
    try:
        return re.fullmatch(pattern, name, re.I) is not None
    except re.error:
        return False


def design_rules(board_path, nets) -> dict | None:
    """Clearances from the board's project file (<board>.kicad_pro), or None if
    there is none. Returns {"file", "gap", "edge", "classes": {net: [class]},
    "notes": [...]}:

      gap   the largest clearance that applies between copper of two of `nets`:
            their net classes' clearances and the board's minimum clearance
            (KiCad uses the larger clearance of the two items).
      edge  the board's copper-to-edge clearance (None if not set).

    Custom rules (.kicad_dru) are not evaluated; a note says so if there are any."""
    import json
    import os
    stem = re.sub(r"\.kicad_pcb$", "", board_path)
    if not os.path.exists(stem + ".kicad_pro"):
        return None
    data = json.load(open(stem + ".kicad_pro", encoding="utf-8"))
    ns = data.get("net_settings") or {}
    classes = {c.get("name"): c for c in ns.get("classes") or []}
    assigned = ns.get("netclass_assignments") or {}
    patterns = ns.get("netclass_patterns") or []
    of = {}
    for n in nets:
        names = assigned.get(n) or []
        names = [names] if isinstance(names, str) else list(names)
        names += [p.get("netclass") for p in patterns
                  if p.get("pattern") and _pattern_match(p["pattern"], n)]
        names += [c for c, v in classes.items() if n in (v.get("nets") or [])]  # KiCad 6
        of[n] = list(dict.fromkeys(c for c in names if c)) or ["Default"]

    def clearance(name):
        value = (classes.get(name) or {}).get("clearance")
        return (classes.get("Default") or {}).get("clearance") if value is None else value

    rules = ((data.get("board") or {}).get("design_settings") or {}).get("rules") or {}
    values = [clearance(c) for cs in of.values() for c in cs] + [rules.get("min_clearance")]
    values = [float(v) for v in values if v is not None and float(v) > 0]  # 0 = not set
    edge = rules.get("min_copper_edge_clearance")
    notes = []
    if os.path.exists(stem + ".kicad_dru"):
        notes.append(f"custom rules in {os.path.basename(stem)}.kicad_dru are not read; "
                     "check the gap against them")
    return {"file": stem + ".kicad_pro", "gap": round(max(values), 4) if values else None,
            "edge": None if edge is None else float(edge), "classes": of, "notes": notes}


def apply_rules(rules, gap=None, edge=None, default_gap=0.5, default_edge=0.5):
    """(gap, edge, log lines) from design_rules() output. An explicit gap/edge
    is kept as a minimum; without rules the defaults are used."""
    def pick(rule, given, default):
        values = [v for v in (rule, given) if v is not None]
        return max(values) if values else default

    if rules is None:
        return (pick(None, gap, default_gap), pick(None, edge, default_edge),
                ["note: no project file (.kicad_pro) next to the board, design rules not read"])
    r_gap, r_edge = rules["gap"], rules["edge"]
    new_gap, new_edge = pick(r_gap, gap, default_gap), pick(r_edge, edge, default_edge)
    classes = ", ".join(f"{n}={'/'.join(c)}" for n, c in rules["classes"].items())
    def mm(v):
        return "not set" if v is None else f"{v:g} mm"
    log = [f"design rules: gap {new_gap:g} mm (clearance {mm(r_gap)}; net classes {classes}), "
           f"edge {new_edge:g} mm (copper-to-edge {mm(r_edge)})"]
    log += [f"  note: {n}" for n in rules["notes"]]
    return new_gap, new_edge, log


def report_html(result: Result, board_path=None, files=None, extra_log=()) -> str:
    """A one-page HTML report (preview inlined, so it is a single file):
    settings, status, zones per net, warnings, log and the written files.
    Print it from the browser to get a PDF."""
    import base64
    import datetime
    import html
    import io
    buf = io.BytesIO()
    render_png(result, buf)
    png = base64.b64encode(buf.getvalue()).decode()
    s = summary(result)
    e = html.escape
    colors = net_colors(result.regions)
    p = result.params or {}
    settings = [("Board", board_path or "-"), ("Layer", result.layer),
                ("Nets", ", ".join(s["nets"])),
                ("Gap between zones", f"{p.get('gap', '-')} mm"),
                ("Clearance to edge", f"{p.get('edge', '-')} mm"),
                ("Warn below width", f"{p.get('min_neck', '-')} mm"),
                ("Grid resolution", f"{p.get('res', '-')} mm"),
                ("Mode", "plain Voronoi" if p.get("plain") else "connected"),
                ("SMD pads as stand-in vias", "yes (preview only)" if p.get("include_smd") else "no"),
                ("Keepout areas", "not used" if result.keepouts is None
                 else f"{len(result.keepouts)} left free")]
    rows = "".join(
        f'<tr><td><span class="sw" style="background:{colors[n]}"></span>{e(n)}</td>'
        f'<td>{z["parts"]}</td><td>{z["area_mm2"]:.1f}</td><td>{z["seeds"]}</td></tr>'
        for n, z in s["zones"].items())
    warn = ("".join(f"<li>{e(w)}</li>" for w in s["warnings"])
            or "<li class=ok>none</li>")
    log = e("\n".join(s["log"] + list(extra_log)))
    out = ""
    if files:
        paths = [files.get("board"), files.get("preview"), *files.get("project", [])]
        out = "<h2>Files</h2><ul>" + "".join(f"<li><code>{e(f)}</code></li>" for f in paths if f) + "</ul>"
    status = ('<p class="status ok">OK: one connected zone per net</p>' if s["ok"] else
              f'<p class="status bad">{len(s["warnings"])} warning(s), see below</p>')
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>kicad-splitplane report: {e(result.layer)}</title>
<style>
body {{ font: 15px/1.45 system-ui, sans-serif; max-width: 900px; margin: 2em auto; padding: 0 1em; color: #222; }}
h1 {{ font-size: 1.5em; margin-bottom: .2em; }} h2 {{ font-size: 1.15em; margin-top: 1.6em; }}
.meta {{ color: #666; margin-top: 0; }}
table {{ border-collapse: collapse; }} td, th {{ border-bottom: 1px solid #ddd; padding: .3em .9em .3em 0; text-align: left; }}
th {{ font-weight: 600; }} .num td:not(:first-child), .num th:not(:first-child) {{ text-align: right; }}
.sw {{ display: inline-block; width: .9em; height: .9em; border-radius: 2px; margin-right: .5em; vertical-align: -.1em; }}
.status {{ font-weight: 600; padding: .5em .8em; border-radius: 4px; display: inline-block; }}
.ok {{ color: #1f7a3a; }} .status.ok {{ background: #e5f4ea; }} .status.bad {{ background: #fdeaea; color: #a52a2a; }}
img {{ max-width: 100%; border: 1px solid #ddd; }}
pre {{ background: #f6f6f6; padding: .8em; overflow-x: auto; font-size: 13px; white-space: pre-wrap; }}
@media print {{ body {{ margin: 0; max-width: none; }} pre {{ white-space: pre-wrap; }} }}
</style></head><body>
<h1>Split plane report: {e(result.layer)}</h1>
<p class="meta">kicad-splitplane {__version__} &middot; {when}</p>
{status}
<p><img src="data:image/png;base64,{png}" alt="preview of the zones"></p>
<h2>Zones</h2>
<table class="num"><tr><th>Net</th><th>Zones</th><th>Area [mm&sup2;]</th><th>Vias/pads</th></tr>{rows}</table>
<h2>Warnings</h2><ul>{warn}</ul>
<h2>Settings</h2>
<table>{"".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in settings)}</table>
{out}
<h2>Log</h2><pre>{log}</pre>
<p class="meta">Next: open the board in KiCad, fill all zones (B) and run DRC.</p>
</body></html>
"""


def write_report(path, result: Result, board_path=None, files=None, extra_log=()) -> str:
    with open(path, "w", encoding="utf-8") as f:
        f.write(report_html(result, board_path, files, extra_log))
    return path


def write_outputs(board_path, out_path, result: Result, colors=True, report=False) -> dict:
    """Write the board, the preview PNG and the project files next to
    `out_path`, as the CLI does. Returns {"board", "preview", "project": [...]}
    and, with report=True (or a path), "report": an HTML report."""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(result.board_text)
    png = re.sub(r"\.kicad_pcb$", "", out_path) + ".png"
    render_png(result, png)
    files = {"board": out_path, "preview": png,
             "project": write_project(board_path, out_path, result.regions, colors=colors)}
    if report:
        path = report if isinstance(report, str) else re.sub(r"\.kicad_pcb$", "", out_path) + "_report.html"
        files["report"] = write_report(path, result, board_path, files)
    return files


def draw(result: Result, ax, title=None):
    """Plot zones and seeds onto a matplotlib Axes."""
    ax.plot(*result.outline.exterior.xy, color="#222", lw=1.5)
    for k, a in enumerate(result.keepouts or []):
        for p in _parts(a):
            ax.fill(*p.exterior.xy, facecolor="none", edgecolor="#777", hatch="///", lw=0.8,
                    zorder=2, label="keepout" if k == 0 else None)
    for h in result.holes:
        if h.net not in result.regions:
            ax.fill(*h.shape.exterior.xy, color="#999", lw=0, zorder=3)
    for i, (net, r) in enumerate(sorted(result.regions.items())):
        c = PALETTE[i % len(PALETTE)]
        for k, p in enumerate(_parts(r)):
            ax.fill(*p.exterior.xy, color=c, alpha=0.45, lw=0, label=net if k == 0 else None)
            for hole in p.interiors:
                ax.fill(*hole.xy, color="white")
        pts = [(x, y) for x, y, n in result.seeds if n == net]
        ax.plot(*zip(*pts), "o", color=c, mec="#222", ms=4.5)
    ax.legend(loc="upper right", framealpha=0.9)
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.set_title(title or f"{result.layer}: one zone per net")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")


# =============================================================================
# 5. CLI
# =============================================================================
class _Parser(argparse.ArgumentParser):
    """With --json, usage errors are reported as JSON on stdout too (same exit code 2)."""
    json_errors = False

    def error(self, message):
        if self.json_errors:
            _print_json({"ok": False, "error": message})
            sys.exit(2)
        super().error(message)


def _print_json(obj):
    import json
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def main(argv=None):
    ap = _Parser(
        prog="kicad_splitplane",
        description="Split a KiCad power layer into one continuous zone per net.")
    ap.json_errors = "--json" in (sys.argv[1:] if argv is None else argv)
    ap.add_argument("board", help=".kicad_pcb file")
    ap.add_argument("--layer", default="In2.Cu", help="target copper layer (default In2.Cu)")
    ap.add_argument("--nets", nargs="+", help="power nets to place on the layer")
    ap.add_argument("--list-nets", action="store_true", help="show supply-like nets and exit")
    ap.add_argument("--gap", type=float, help="gap between zones [mm] (default 0.5)")
    ap.add_argument("--edge", type=float, help="clearance to board edge [mm] (default 0.5)")
    ap.add_argument("--min-neck", type=float, default=1.0, help="warn below this copper width [mm]")
    ap.add_argument("--res", type=float, default=0.5, help="grid resolution [mm]; try 0.3-0.6 if vias get trapped")
    ap.add_argument("--include-smd", action="store_true", help="use SMD pads as stand-in vias (preview before fanout)")
    ap.add_argument("--plain", action="store_true", help="skip connecting the vias (faster, may create islands)")
    ap.add_argument("--no-smooth", action="store_true", help="keep the raw grid outlines instead of smooth 45-degree ones")
    ap.add_argument("--no-retry", action="store_true",
                    help="if the split has warnings, do not try growing the zones width first")
    ap.add_argument("--keep-old", action="store_true", help="keep existing zones of these nets on the layer")
    ap.add_argument("--no-colors", action="store_true", help="don't give the nets their preview colours in the project file")
    ap.add_argument("--rules", action="store_true",
                    help="take gap and edge clearance from the board's design rules (.kicad_pro); "
                         "--gap/--edge then act as minimums")
    ap.add_argument("--keepouts", action="store_true",
                    help="leave the layer's keepout areas (no copper pour) free")
    ap.add_argument("--current", nargs="+", metavar="NET=AMPS",
                    help="also check that these zones are wide enough for their current, e.g. +5V=3 "
                         "(IPC-2221; the zones do not change)")
    ap.add_argument("--copper-um", type=float, metavar="UM",
                    help="with --current: copper thickness of the layer [um] (default: the board's stackup, else 35)")
    ap.add_argument("--temp-rise", type=float, default=10.0, metavar="K",
                    help="with --current: allowed temperature rise [K] (default 10)")
    ap.add_argument("--report", nargs="?", const=True, metavar="HTML",
                    help="also write an HTML report (default: <out>_report.html)")
    ap.add_argument("--out", help="output board (default: <board>_splitplane.kicad_pcb)")
    ap.add_argument("--json", action="store_true",
                    help="print one JSON object instead of text (same files and exit codes)")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)
    if a.json:
        return _main_json(ap, a)

    text = open(a.board, encoding="utf-8").read()
    if a.list_nets:
        print(f"{'net':<20} {'vias/THT':>9} {'SMD':>5}")
        for n, t, s in list_power_candidates(text):
            print(f"{n:<20} {t:>9} {s:>5}")
        return 0
    if not a.nets:
        ap.error("--nets is required (use --list-nets to see candidates)")
    gap, edge, notes = _gap_edge(a)
    try:
        r = process(text, a.layer, a.nets, gap, edge, a.min_neck, a.res,
                    a.include_smd, a.plain, a.keep_old, smooth=not a.no_smooth, keepouts=a.keepouts,
                    currents=parse_currents(a.current), copper_um=a.copper_um, temp_rise=a.temp_rise,
                    retry=not a.no_retry,
                    progress=lambda i, n: print(f"  routing order {i + 1}/{n}", end="\r", file=sys.stderr))
    except ValueError as e:
        sys.exit(f"error: {e}")
    r.log[:0] = notes
    print(" " * 40, end="\r", file=sys.stderr)
    for line in r.log:
        print(("  " if line.startswith("!") else "") + line)
    out = a.out or re.sub(r"\.kicad_pcb$", "", a.board) + "_splitplane.kicad_pcb"
    files = write_outputs(a.board, out, r, colors=not a.no_colors, report=a.report or False)
    print(f"wrote {files['board']}\nwrote {files['preview']}")
    for path in files["project"]:
        print(f"wrote {path}" + ("" if a.no_colors else " (net colours as in the preview)"))
    if "report" in files:
        print(f"wrote {files['report']}")
    return 0 if r.ok else 1


def _gap_edge(a):
    """gap, edge and log lines for the CLI: the options, or with --rules the
    board's design rules (an explicit --gap/--edge is then a minimum)."""
    if not a.rules:
        return (0.5 if a.gap is None else a.gap), (0.5 if a.edge is None else a.edge), []
    return apply_rules(design_rules(a.board, a.nets), a.gap, a.edge)


def _main_json(ap, a):
    """main() with --json: the same work, files and exit codes; stdout is one
    JSON object. Errors give {"ok": false, "error": ...}."""
    try:
        text = open(a.board, encoding="utf-8").read()
    except OSError as e:
        _print_json({"ok": False, "error": str(e)})
        return 1
    if a.list_nets:
        _print_json({"ok": True, "nets": [{"name": n, "vias_tht": t, "smd": s}
                                          for n, t, s in list_power_candidates(text)]})
        return 0
    if not a.nets:
        ap.error("--nets is required (use --list-nets to see candidates)")
    gap, edge, notes = _gap_edge(a)
    try:
        r = process(text, a.layer, a.nets, gap, edge, a.min_neck, a.res,
                    a.include_smd, a.plain, a.keep_old, smooth=not a.no_smooth, keepouts=a.keepouts,
                    currents=parse_currents(a.current), copper_um=a.copper_um, temp_rise=a.temp_rise,
                    retry=not a.no_retry)
    except ValueError as e:
        _print_json({"ok": False, "error": str(e)})
        return 1
    r.log[:0] = notes
    out = a.out or re.sub(r"\.kicad_pcb$", "", a.board) + "_splitplane.kicad_pcb"
    extra = {"gap": gap, "edge": edge} if a.rules else {}
    _print_json({**summary(r), **extra,
                 "files": write_outputs(a.board, out, r, colors=not a.no_colors, report=a.report or False)})
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
