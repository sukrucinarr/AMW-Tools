"""
Graph-to-STEP Converter

Converts DGL half-edge graphs (.bin) into STEP CAD models via two surface strategies:

  Standard mode (default):
    BRepFill_Filling with Voronoi interior point constraints.

  UV mode (--use-uv):
    RBF-interpolated B-spline surface fitted from UV-XYZ sample pairs,

Pipeline:
  1. Load the DGL graph from a .bin file
  2. Build the half-edge data structure (vertices, edges, twins)
  3. Establish next/prev connectivity via the Hungarian algorithm
  4. Extract face loops from the half-edge structure
  5. Create B-Rep faces
  6. Sew faces and export as STEP + STL

Graph conventions:
  graph.ndata['x']                [N, 3]   vertex coordinates
  graph.edata['x']                [E, curve_samples, normal_samples, 3]  VHP samples
  graph.edata['next_half_edge']   [E, normal_samples, 3]
  graph.edata['edge_inner_outer'] [E, 1]   inner/outer loop flag
  graph.edata['uv']               [E, curve_samples, normal_samples, 2]  UV coords (UV mode)
"""

import os
import random
import signal
import multiprocessing as mp

import numpy as np
import torch
import dgl
from scipy.optimize import linear_sum_assignment
from scipy.interpolate import RBFInterpolator

from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec
from OCC.Core.TColgp import TColgp_Array1OfPnt, TColgp_Array2OfPnt
from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_PointsToBSplineSurface
from OCC.Core.GeomAbs import GeomAbs_C2
from OCC.Core.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform,
)
from OCC.Core.BRepCheck import BRepCheck_Analyzer
from OCC.Core.TopoDS import topods
from OCC.Core.TopAbs import TopAbs_REVERSED
from OCC.Core.ShapeFix import ShapeFix_Wire

from halfedge_brep_reconstructor import (
    HalfEdge, Vertex,
    extract_loops,
    create_faces_from_loops,
    match_inner_wires_to_faces, create_faces_with_inner_loops,
    add_pcurves_to_edges, fix_wires, fix_face,
    sew_faces, export_to_step, export_to_stl,
)


# ---------------------------------------------------------------------------
# Graph loading and de-normalization
# ---------------------------------------------------------------------------

def load_graph(bin_file):
    """Load a DGL graph from a .bin file."""
    graph = dgl.load_graphs(bin_file)[0][0]

    src, dst = graph.edges()
    edge_set = set()
    self_loops = 0
    multi_edges = 0

    for i in range(len(src)):
        s, d = src[i].item(), dst[i].item()
        if s == d:
            self_loops += 1
        edge = (s, d)
        if edge in edge_set:
            multi_edges += 1
        edge_set.add(edge)

    return graph


def inverse_process_graph(graph, num_curve_samples=6, num_normal_samples=4):
    """De-normalize edge geometry: recover absolute coordinates from relative offsets."""
    g = graph
    src, dst = g.edges()
    g.edata['ori_edge_data'] = g.edata["x"].clone()

    for eid in range(g.number_of_edges()):
        edge_data = g.edata["x"][eid].clone()
        next_edge_data = g.edata["next_half_edge"][eid].clone()
        start_points = g.ndata["x"][src[eid]]
        end_points = g.ndata["x"][dst[eid]]

        t = torch.linspace(0, 1, num_curve_samples + 2, device=edge_data.device)[1:-1]
        interpolated_points = (
            start_points.unsqueeze(0).unsqueeze(0) * (1 - t).unsqueeze(-1).unsqueeze(0)
            + end_points.unsqueeze(0).unsqueeze(0) * t.unsqueeze(-1).unsqueeze(0)
        )

        edge_data[:, 0, :] = edge_data[:, 0, :] + interpolated_points.squeeze(0)
        for i in range(1, num_normal_samples):
            edge_data[:, i, :] = edge_data[:, i, :] + edge_data[:, i - 1, :]

        next_edge_data[0, :] = next_edge_data[0, :] + end_points
        for i in range(1, num_normal_samples):
            next_edge_data[i, :] = next_edge_data[i, :] + next_edge_data[i - 1, :]

        g.edata["x"][eid] = edge_data
        g.edata["next_half_edge"][eid] = next_edge_data

    return g


def create_bspline_curve(graph, src_id, dst_id, edge_points, he, twin_he):
    """Fit a B-spline through edge sample points and assign to both half-edges.

    Normalizes to unit scale before fitting, then transforms back.
    """
    curve_points = edge_points[:, 0, :]

    all_points = torch.cat([
        graph.ndata['x'][src_id].unsqueeze(0),
        curve_points,
        graph.ndata['x'][dst_id].unsqueeze(0),
    ], dim=0)

    pts_np = all_points.numpy()
    center = pts_np.mean(axis=0)
    scale = max(np.abs(pts_np - center).max(), 1e-12)
    pts_norm = (pts_np - center) / scale

    occ_points = TColgp_Array1OfPnt(1, len(pts_norm))
    for i, pt in enumerate(pts_norm):
        occ_points.SetValue(i + 1, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))

    curve_builder = GeomAPI_PointsToBSpline(occ_points, 1, 8, GeomAbs_C2, 5e-3)
    if not curve_builder.IsDone():
        return

    curve = curve_builder.Curve()
    edge_norm = BRepBuilderAPI_MakeEdge(curve).Edge()

    trsf = gp_Trsf()
    trsf.SetScaleFactor(float(scale))
    trsf_t = gp_Trsf()
    trsf_t.SetTranslation(gp_Vec(float(center[0]), float(center[1]), float(center[2])))

    trsf_back = gp_Trsf()
    trsf_back.Multiply(trsf_t)
    trsf_back.Multiply(trsf)

    edge = BRepBuilderAPI_Transform(edge_norm, trsf_back, True).Shape()
    he.edge = edge
    twin_he.edge = edge.Reversed()


# ---------------------------------------------------------------------------
# Shared half-edge infrastructure
# ---------------------------------------------------------------------------

def build_halfedge_structure(graph):
    """Initialize empty half-edge containers and create Vertex objects."""
    vertices = {}   # (x, y, z) -> Vertex
    halfedges = []
    edge_map = {}   # ((x1,y1,z1), (x2,y2,z2)) -> HalfEdge

    for nid in range(graph.number_of_nodes()):
        coord = tuple(graph.ndata['x'][nid].tolist())
        vertices[coord] = Vertex(coord)

    return vertices, halfedges, edge_map


def build_edge_connections(vertices):
    """Establish next/prev links between half-edges at each vertex.

    Uses the Hungarian algorithm to optimally match incoming to outgoing
    half-edges based on curve-sample similarity. Twin pairs are excluded.
    """
    for vertex in vertices:
        outgoing = vertex.out_halfedges
        incoming = vertex.in_halfedges

        if len(outgoing) <= 1 or len(incoming) <= 1:
            continue

        assert len(incoming) == len(outgoing), (
            "Incoming and outgoing half-edge counts must be equal"
        )

        n = len(incoming)
        cost_matrix = np.full((n, n), float('inf'))

        for i, inc_he in enumerate(incoming):
            if inc_he is None or not hasattr(inc_he, 'next_curve_samples'):
                continue
            for j, out_he in enumerate(outgoing):
                if out_he is None or not hasattr(out_he, 'curve_samples'):
                    continue
                if inc_he.twin is not None and out_he == inc_he.twin:
                    continue
                if (isinstance(inc_he.next_curve_samples, torch.Tensor)
                        and isinstance(out_he.curve_samples, torch.Tensor)):
                    num_ns = inc_he.next_curve_samples.shape[0]
                    next_pts = inc_he.next_curve_samples
                    out_pts = out_he.curve_samples[:num_ns, 0, :]
                    cost_matrix[i][j] = torch.norm(next_pts - out_pts, dim=1).sum().item()

        row_ind, col_ind = linear_sum_assignment(cost_matrix)

        for i, j in zip(row_ind, col_ind):
            if cost_matrix[i][j] != float('inf'):
                incoming[i].next = outgoing[j]
                outgoing[j].prev = incoming[i]


# ---------------------------------------------------------------------------
# Optional VHP patch visualization (OBJ quad-mesh export)
# ---------------------------------------------------------------------------

def _he_curve_samples_as_np(he):
    """Return half-edge curve_samples as a (rows, cols, 3) ndarray, or None."""
    pts = he.curve_samples
    if pts is None:
        return None
    if isinstance(pts, torch.Tensor):
        pts = pts.detach().cpu().numpy()
    else:
        pts = np.asarray(pts)
    if pts.ndim != 3 or pts.shape[-1] != 3:
        return None
    return pts


def _he_endpoint_xyz(he):
    """Return (start_xyz, end_xyz) tuples for a half-edge, or None if missing.

    Start vertex is ``he.vertex``; end vertex is ``he.next.vertex`` when next
    has been wired up, otherwise falls back to ``he.twin.vertex`` (the twin
    starts where this half-edge ends).
    """
    start = he.vertex.point if he.vertex else None
    end_v = ((he.next.vertex if he.next else None)
             or (he.twin.vertex if he.twin else None))
    end = end_v.point if end_v else None
    return start, end


def export_vhp_patches_obj(loops, output_file):
    """Export per-loop VHP sample grids as a grouped quad-mesh OBJ.

    Each loop (closed wire) corresponds to one face; every half-edge inside
    the loop contributes one patch of shape (curve_samples, normal_samples, 3).
    Patches from the same loop are written under an OBJ ``g face_NNN`` group
    so they can be split by face downstream.

    For each patch we additionally emit a triangle fan that closes the
    surface at the half-edge endpoints:
      - start vertex  -> every adjacent pair in the first cross-section
                         ``patch[0, j]``, ``patch[0, j+1]``
      - end   vertex  -> every adjacent pair in the last  cross-section
                         ``patch[-1, j]``, ``patch[-1, j+1]``
    Adjacent patches in a loop are also bridged at the outer normal offset
    via a triangle ``(shared_vertex, prev[-1, -1], next[0, -1])`` (with
    wrap-around between the last and the first patch), so the per-face
    boundary is a closed strip.
    """
    face_patches = []
    for loop in loops:
        patches = []
        for he in loop:
            pts = _he_curve_samples_as_np(he)
            if pts is None:
                continue
            start, end = _he_endpoint_xyz(he)
            patches.append((pts, start, end))
        face_patches.append(patches)

    if not any(face_patches):
        print("No VHP patches to export")
        return

    vertex_offset = 0
    with open(output_file, "w") as f:
        for face_idx, patches in enumerate(face_patches):
            if not patches:
                continue
            f.write(f"g face_{face_idx:03d}\n")
            first_top = None     # first patch's patch[0, -1] OBJ idx (for wrap-around)
            first_start = None   # first patch's start-vertex OBJ idx (for wrap-around)
            prev_top = None      # previous patch's patch[-1, -1] OBJ idx
            for patch, start, end in patches:
                rows, cols, _ = patch.shape
                patch_base = vertex_offset
                for v in patch.reshape(-1, 3).tolist():
                    f.write(f"v {v[0]} {v[1]} {v[2]}\n")
                for i in range(rows - 1):
                    for j in range(cols - 1):
                        a = patch_base + i * cols + j + 1
                        b = patch_base + i * cols + (j + 1) + 1
                        c = patch_base + (i + 1) * cols + (j + 1) + 1
                        d = patch_base + (i + 1) * cols + j + 1
                        f.write(f"f {a} {b} {c} {d}\n")
                first_t = patch_base + cols                    # patch[0, -1]
                last_t  = patch_base + rows * cols             # patch[-1, -1]
                last_row_base = patch_base + (rows - 1) * cols
                vertex_offset = patch_base + rows * cols
                start_idx = None
                if start is not None:
                    f.write(f"v {start[0]} {start[1]} {start[2]}\n")
                    vertex_offset += 1
                    start_idx = vertex_offset
                    for j in range(cols - 1):
                        f.write(f"f {start_idx} "
                                f"{patch_base + j + 1} {patch_base + j + 2}\n")
                    if prev_top is not None:
                        f.write(f"f {start_idx} {prev_top} {first_t}\n")
                if end is not None:
                    f.write(f"v {end[0]} {end[1]} {end[2]}\n")
                    vertex_offset += 1
                    end_idx = vertex_offset
                    for j in range(cols - 1):
                        f.write(f"f {end_idx} "
                                f"{last_row_base + j + 1} {last_row_base + j + 2}\n")
                if first_top is None:
                    first_top = first_t
                    first_start = start_idx
                prev_top = last_t
            if (first_start is not None and prev_top is not None
                    and first_top is not None):
                f.write(f"f {first_start} {prev_top} {first_top}\n")

    n_faces = sum(1 for ps in face_patches if ps)
    n_patches = sum(len(ps) for ps in face_patches)
    print(f"Exported VHP patches: {output_file} "
          f"({n_faces} face groups, {n_patches} patches)")


# ---------------------------------------------------------------------------
# Unwrap mode: per-face conformal UV (LSCM) on the welded patch strip mesh
# ---------------------------------------------------------------------------
#
# Given one closed loop (= one face), every half-edge contributes a VHP
# (curve_samples x normal_samples x 3) patch.  Using exactly the same
# topology as ``export_vhp_patches_obj`` (quads + start/end vertex fans +
# adjacent-patch bridges + wrap-around) we build ONE connected triangle mesh
# per face, weld coincident vertices (the wire endpoints shared by adjacent
# half-edges), then run a Lévy 2002-style LSCM solve to obtain a conformal
# UV embedding.  Finally, per-vertex UVs are scattered back to each half-edge
# as a (curve_samples x normal_samples x 2) ``uv_samples`` tensor so the
# downstream UV pipeline (``create_faces_from_loops_uv``) can reuse the same
# RBF-fitted B-spline surface logic.

def _build_face_triangle_mesh(patches, weld_decimals=8):
    """Triangulate per-half-edge patches into a single connected mesh.

    Reproduces the topology emitted by :func:`export_vhp_patches_obj` and
    welds duplicate vertices via spatial quantization (``weld_decimals``
    decimal places).  Welding mainly merges the wire endpoints shared by
    adjacent half-edges (start of patch_k == end of patch_{k-1}).

    Returns:
        vertices         : (V, 3)   ndarray of welded vertex coordinates.
        triangles        : (F, 3)   ndarray of vertex indices.
        patch_grids      : list of (rows, cols) int ndarrays - one per patch,
                           giving the welded vertex index of every grid sample.
    """
    vertices = []
    weld_map = {}

    def _add_vertex(xyz):
        if xyz is None:
            return -1
        arr = np.asarray(xyz, dtype=np.float64)
        key = tuple(np.round(arr, decimals=weld_decimals))
        idx = weld_map.get(key)
        if idx is None:
            idx = len(vertices)
            vertices.append(arr)
            weld_map[key] = idx
        return idx

    patch_grids = []
    fan_indices = []
    for patch, start, end in patches:
        rows, cols, _ = patch.shape
        idx_grid = np.empty((rows, cols), dtype=np.int64)
        for i in range(rows):
            for j in range(cols):
                idx_grid[i, j] = _add_vertex(patch[i, j])
        patch_grids.append(idx_grid)
        fan_indices.append((_add_vertex(start), _add_vertex(end)))

    triangles = []
    first_top = None
    first_start = None
    prev_top = None

    for (patch, _, _), idx_grid, (s_idx, e_idx) in zip(patches, patch_grids, fan_indices):
        rows, cols = idx_grid.shape

        for i in range(rows - 1):
            for j in range(cols - 1):
                a = idx_grid[i, j]
                b = idx_grid[i, j + 1]
                c = idx_grid[i + 1, j + 1]
                d = idx_grid[i + 1, j]
                triangles.append((a, b, c))
                triangles.append((a, c, d))

        first_t = idx_grid[0, cols - 1]
        last_t = idx_grid[rows - 1, cols - 1]

        if s_idx >= 0:
            # Flipped vs. export_vhp_patches_obj so the start-fan winding
            # agrees with the patch quads on the shared (i=0) edge.
            for j in range(cols - 1):
                triangles.append((s_idx, idx_grid[0, j + 1], idx_grid[0, j]))
            if prev_top is not None:
                triangles.append((s_idx, prev_top, first_t))

        if e_idx >= 0:
            for j in range(cols - 1):
                triangles.append((e_idx, idx_grid[rows - 1, j], idx_grid[rows - 1, j + 1]))

        if first_top is None:
            first_top = first_t
            first_start = s_idx
        prev_top = last_t

    if (first_start is not None and prev_top is not None
            and first_top is not None and first_start >= 0):
        triangles.append((first_start, prev_top, first_top))

    if not vertices or not triangles:
        return None, None, None

    return (
        np.asarray(vertices, dtype=np.float64),
        np.asarray(triangles, dtype=np.int64),
        patch_grids,
    )


def _boundary_vertices(triangles, n_vertices):
    """Return the index set of mesh-boundary vertices (edges used by 1 face)."""
    edge_count = {}
    for tri in triangles:
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            key = (a, b) if a < b else (b, a)
            edge_count[key] = edge_count.get(key, 0) + 1

    boundary = set()
    for (a, b), cnt in edge_count.items():
        if cnt == 1:
            boundary.add(int(a))
            boundary.add(int(b))
    if not boundary:
        boundary = set(range(n_vertices))
    return np.array(sorted(boundary), dtype=np.int64)


def _farthest_pair(positions, candidates):
    """Greedy two-step approximation of the diameter pair within ``candidates``."""
    pts = positions[candidates]
    d0 = np.linalg.norm(pts - pts[0], axis=1)
    i0 = int(np.argmax(d0))
    d1 = np.linalg.norm(pts - pts[i0], axis=1)
    i1 = int(np.argmax(d1))
    return int(candidates[i0]), int(candidates[i1])


def _lscm_solve(positions, triangles, pin_a, pin_b,
                pin_uv_a=(0.0, 0.0), pin_uv_b=(1.0, 0.0)):
    """Conformal UV embedding via LSCM (Lévy 2002).

    Minimizes ``sum_T |M_T(W)|^2`` where, for triangle T = (i, j, k) with
    local 2D embedding (x_i, x_j, x_k) as complex numbers,

        M_T(W) = W_i (x_j - x_k) + W_j (x_k - x_i) + W_k (x_i - x_j),

    treating ``W_v = u_v + i v_v`` as the complex UV.  Two vertices are pinned
    to remove the global similarity gauge.  Returns a (V, 2) ndarray; or
    ``None`` if the linear system is degenerate.
    """
    from scipy.sparse import csr_matrix
    from scipy.sparse.linalg import lsqr

    n_v = positions.shape[0]
    rows_idx = []
    cols_idx = []
    data = []

    for t_idx, (i, j, k) in enumerate(triangles):
        p_i, p_j, p_k = positions[i], positions[j], positions[k]
        e1 = p_j - p_i
        e2 = p_k - p_i
        len1 = np.linalg.norm(e1)
        if len1 < 1e-14:
            continue
        ex = e1 / len1
        normal = np.cross(e1, e2)
        nlen = np.linalg.norm(normal)
        if nlen < 1e-14:
            continue
        ey = np.cross(normal / nlen, ex)

        x_i = (0.0, 0.0)
        x_j = (len1, 0.0)
        x_k = (float(np.dot(e2, ex)), float(np.dot(e2, ey)))

        coeffs = [
            (i, (x_j[0] - x_k[0], x_j[1] - x_k[1])),
            (j, (x_k[0] - x_i[0], x_k[1] - x_i[1])),
            (k, (x_i[0] - x_j[0], x_i[1] - x_j[1])),
        ]
        for vert, (cre, cim) in coeffs:
            rows_idx.append(2 * t_idx); cols_idx.append(vert);          data.append(cre)
            rows_idx.append(2 * t_idx); cols_idx.append(n_v + vert);    data.append(-cim)
            rows_idx.append(2 * t_idx + 1); cols_idx.append(vert);      data.append(cim)
            rows_idx.append(2 * t_idx + 1); cols_idx.append(n_v + vert); data.append(cre)

    if not data:
        return None

    M = csr_matrix(
        (data, (rows_idx, cols_idx)),
        shape=(2 * triangles.shape[0], 2 * n_v),
    )

    pinned_cols = np.array([pin_a, n_v + pin_a, pin_b, n_v + pin_b], dtype=np.int64)
    pinned_vals = np.array([pin_uv_a[0], pin_uv_a[1], pin_uv_b[0], pin_uv_b[1]],
                           dtype=np.float64)

    free_mask = np.ones(2 * n_v, dtype=bool)
    free_mask[pinned_cols] = False

    M_free = M[:, free_mask]
    M_pin = M[:, ~free_mask]
    rhs = -np.asarray(M_pin @ pinned_vals).ravel()

    try:
        sol = lsqr(M_free, rhs, atol=1e-10, btol=1e-10, iter_lim=20000)[0]
    except Exception:
        return None

    full = np.zeros(2 * n_v, dtype=np.float64)
    full[~free_mask] = pinned_vals
    full[free_mask] = sol

    uv = np.column_stack([full[:n_v], full[n_v:]])
    if not np.all(np.isfinite(uv)):
        return None
    return uv


def _pca_uv_fallback(positions):
    """Project vertices to their best-fit plane (used if LSCM fails)."""
    centered = positions - positions.mean(axis=0)
    _, _, vh = np.linalg.svd(centered, full_matrices=False)
    return centered @ vh[:2].T


def _unwrap_face_uv(loop, weld_decimals=8):
    """Compute per-half-edge UV grids by LSCM-unwrapping the loop's patch strip.

    Returns a list of length ``len(loop)`` where each entry is either a
    ``(rows, cols, 2)`` float ndarray of UV coordinates (normalized to
    ``[0, 1]^2``) or ``None`` if the corresponding half-edge has no patch.
    Returns ``None`` if the unwrap could not be performed at all.
    """
    patches_with_he = []
    for he in loop:
        pts = _he_curve_samples_as_np(he)
        if pts is None:
            patches_with_he.append((he, None))
            continue
        start, end = _he_endpoint_xyz(he)
        patches_with_he.append((he, (pts, start, end)))

    valid_patches = [p for _, p in patches_with_he if p is not None]
    if not valid_patches:
        return None

    vertices, triangles, patch_grids = _build_face_triangle_mesh(
        valid_patches, weld_decimals=weld_decimals,
    )
    if vertices is None or len(vertices) < 3 or len(triangles) < 1:
        return None

    boundary = _boundary_vertices(triangles, vertices.shape[0])
    pin_pool = boundary if boundary.size >= 2 else np.arange(vertices.shape[0])
    pin_a, pin_b = _farthest_pair(vertices, pin_pool)

    uv = _lscm_solve(vertices, triangles, pin_a, pin_b)
    if uv is None:
        uv = _pca_uv_fallback(vertices)

    uv_min = uv.min(axis=0)
    uv_max = uv.max(axis=0)
    span = np.where(uv_max - uv_min < 1e-12, 1.0, uv_max - uv_min)
    uv = (uv - uv_min) / span

    valid_iter = iter(patch_grids)
    result = []
    for _, p in patches_with_he:
        if p is None:
            result.append(None)
            continue
        idx_grid = next(valid_iter)
        result.append(uv[idx_grid])
    return result


def attach_unwrap_uv_to_loops(loops):
    """Run LSCM unwrap per loop and write ``he.uv_samples`` for every half-edge.

    Each loop is unwrapped independently (one UV chart per face).  On
    failure, the loop's half-edges are left with ``uv_samples = None`` and
    ``create_faces_from_loops_uv`` will simply skip them.
    """
    n_ok = 0
    for idx, loop in enumerate(loops):
        try:
            patch_uvs = _unwrap_face_uv(loop)
        except Exception as exc:
            print(f"  Loop {idx}: LSCM unwrap raised {type(exc).__name__}: {exc}")
            patch_uvs = None

        if patch_uvs is None:
            for he in loop:
                he.uv_samples = None
            print(f"  Loop {idx}: unwrap failed - no UV assigned")
            continue

        for he, uv in zip(loop, patch_uvs):
            if uv is None:
                he.uv_samples = None
            else:
                he.uv_samples = torch.from_numpy(np.ascontiguousarray(uv)).float()
        n_ok += 1

    print(f"Unwrap: {n_ok}/{len(loops)} loops parameterized")


# ---------------------------------------------------------------------------
# Standard mode: half-edge creation (no UV)
# ---------------------------------------------------------------------------

def create_halfedges(graph, vertices, halfedges, edge_map):
    """Create HalfEdge objects, pair twins, and fit B-spline curves."""
    src, dst = graph.edges()

    for eid in range(graph.number_of_edges()):
        start_coord = tuple(graph.ndata['x'][src[eid]].tolist())
        end_coord = tuple(graph.ndata['x'][dst[eid]].tolist())

        he = HalfEdge()
        he.vertex = vertices[start_coord]
        he.curve_samples = graph.edata['x'][eid]
        he.next_curve_samples = graph.edata['next_half_edge'][eid]
        he.edge_inner_outer = graph.edata['edge_inner_outer'][eid]

        vertices[start_coord].out_halfedges.append(he)
        vertices[end_coord].in_halfedges.append(he)

        reverse_key = (end_coord, start_coord)
        if reverse_key in edge_map:
            twin_he = edge_map[reverse_key]

            fwd_curve = he.curve_samples[:, 0, :]
            rev_curve = torch.flip(twin_he.curve_samples[:, 0, :], dims=[0])
            averaged = (fwd_curve + rev_curve) / 2

            he.curve_samples[:, 0, :] = averaged
            twin_he.curve_samples[:, 0, :] = torch.flip(averaged, dims=[0])

            he.twin = twin_he
            twin_he.twin = he

            create_bspline_curve(graph, src[eid], dst[eid],
                                 graph.edata['x'][eid], he, twin_he)

        edge_map[(start_coord, end_coord)] = he
        halfedges.append(he)

    return halfedges


# ---------------------------------------------------------------------------
# UV mode: half-edge creation and surface fitting
# ---------------------------------------------------------------------------

def create_halfedges_with_uv(graph, vertices, halfedges, edge_map):
    """Create HalfEdge objects with UV samples attached."""
    src, dst = graph.edges()
    has_uv = "uv" in graph.edata

    for eid in range(graph.number_of_edges()):
        start_coord = tuple(graph.ndata["x"][src[eid]].tolist())
        end_coord = tuple(graph.ndata["x"][dst[eid]].tolist())

        he = HalfEdge()
        he.vertex = vertices[start_coord]
        he.curve_samples = graph.edata["x"][eid]
        he.next_curve_samples = graph.edata["next_half_edge"][eid]
        he.edge_inner_outer = graph.edata["edge_inner_outer"][eid]
        he.uv_samples = graph.edata["uv"][eid] if has_uv else None

        vertices[start_coord].out_halfedges.append(he)
        vertices[end_coord].in_halfedges.append(he)

        reverse_key = (end_coord, start_coord)
        if reverse_key in edge_map:
            twin_he = edge_map[reverse_key]

            fwd = he.curve_samples[:, 0, :]
            rev = torch.flip(twin_he.curve_samples[:, 0, :], dims=[0])
            avg = (fwd + rev) / 2
            he.curve_samples[:, 0, :] = avg
            twin_he.curve_samples[:, 0, :] = torch.flip(avg, dims=[0])

            he.twin = twin_he
            twin_he.twin = he

            create_bspline_curve(
                graph, src[eid], dst[eid], graph.edata["x"][eid], he, twin_he
            )

        edge_map[(start_coord, end_coord)] = he
        halfedges.append(he)

    return halfedges


def _dedup_uv_by_radius(uv_points, xyz_points, eps):
    """Merge UV points closer than eps (grid quantization)."""
    keys = np.round(uv_points / eps).astype(np.int64)
    bucket = {}
    for i, k in enumerate(map(tuple, keys)):
        bucket.setdefault(k, []).append(i)

    uv_new, xyz_new = [], []
    for inds in bucket.values():
        uv_new.append(uv_points[inds].mean(axis=0))
        xyz_new.append(xyz_points[inds].mean(axis=0))
    return np.asarray(uv_new), np.asarray(xyz_new)


def _fit_bspline_surface(uv_points, xyz_points, grid_size=16):
    """Fit a B-spline surface from scattered UV-XYZ pairs via RBF interpolation.

    Normalizes XYZ to unit scale before fitting, then transforms back.
    Returns (surface, grid_xyz, u_lin, v_lin) or (None, None, None, None) on failure.
    """
    from OCC.Core.Approx import Approx_IsoParametric

    xyz_center = xyz_points.mean(axis=0)
    xyz_scale = max(np.abs(xyz_points - xyz_center).max(), 1e-12)

    u_min, v_min = uv_points.min(axis=0)
    u_max, v_max = uv_points.max(axis=0)

    u_lin = np.linspace(u_min, u_max, grid_size)
    v_lin = np.linspace(v_min, v_max, grid_size)
    uu, vv = np.meshgrid(u_lin, v_lin, indexing="ij")

    uv_dedup, xyz_dedup = _dedup_uv_by_radius(uv_points, xyz_points, eps=1e-9)
    xyz_dedup_norm = (xyz_dedup - xyz_center) / xyz_scale

    query = np.stack([uu.ravel(), vv.ravel()], axis=-1)
    grid_xyz_norm = np.zeros((grid_size, grid_size, 3))

    for d in range(3):
        rbf = RBFInterpolator(
            uv_dedup, xyz_dedup_norm[:, d:d + 1],
            kernel="thin_plate_spline", smoothing=0.0,
        )
        grid_xyz_norm[:, :, d] = rbf(query).reshape(grid_size, grid_size)

    grid_xyz = grid_xyz_norm * xyz_scale + xyz_center

    occ_pts = TColgp_Array2OfPnt(1, grid_size, 1, grid_size)
    for i in range(grid_size):
        for j in range(grid_size):
            occ_pts.SetValue(
                i + 1, j + 1,
                gp_Pnt(float(grid_xyz_norm[i, j, 0]),
                       float(grid_xyz_norm[i, j, 1]),
                       float(grid_xyz_norm[i, j, 2])),
            )

    try:
        fitter = GeomAPI_PointsToBSplineSurface()
        fitter.Init(occ_pts, Approx_IsoParametric, 2, 2, GeomAbs_C2, 1e-3, False)
        if fitter.IsDone():
            surf_norm = fitter.Surface()

            trsf = gp_Trsf()
            trsf.SetScaleFactor(float(xyz_scale))
            trsf_t = gp_Trsf()
            trsf_t.SetTranslation(gp_Vec(
                float(xyz_center[0]), float(xyz_center[1]), float(xyz_center[2]),
            ))
            trsf_back = gp_Trsf()
            trsf_back.Multiply(trsf_t)
            trsf_back.Multiply(trsf)

            surf_norm.Transform(trsf_back)
            return surf_norm, grid_xyz, u_lin, v_lin
    except Exception as e:
        print(f"  Surface fitting exception: {e}")

    return None, None, None, None


def _visualize_loop_samples(loop_idx, he_data, u_lin, v_lin, grid_xyz, debug_dir):
    """Save a PNG showing UV scatter, XYZ scatter, and interpolated surface grid."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.cm as cm
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401

    n_edges = len(he_data)
    cmap = cm.get_cmap("tab20", max(n_edges, 1))
    colors = [cmap(i) for i in range(n_edges)]

    has_grid = grid_xyz is not None and u_lin is not None and v_lin is not None
    ncols = 3 if has_grid else 2
    fig = plt.figure(figsize=(6 * ncols, 5))

    ax_uv = fig.add_subplot(1, ncols, 1)
    ax_uv.set_title(f"Loop {loop_idx} - UV samples")
    ax_uv.set_xlabel("U")
    ax_uv.set_ylabel("V")
    ax_uv.set_aspect("equal", adjustable="datalim")

    for i, (uv, _) in enumerate(he_data):
        c = colors[i]
        cs, ns, _ = uv.shape
        for s in range(cs):
            ax_uv.plot(uv[s, :, 0], uv[s, :, 1], "-", color=c, alpha=0.25, linewidth=0.8)
        ax_uv.scatter(uv[:, 0, 0], uv[:, 0, 1], color=c, s=35, zorder=4, label=f"e{i}")
        if ns > 1:
            pts = uv[:, 1:, :].reshape(-1, 2)
            ax_uv.scatter(pts[:, 0], pts[:, 1], color=c, s=8, alpha=0.35, zorder=3)

    if has_grid:
        uu, vv = np.meshgrid(u_lin, v_lin, indexing="ij")
        ax_uv.plot(uu.ravel(), vv.ravel(), "k+", markersize=3, alpha=0.4, label="grid")
    ax_uv.legend(fontsize=6, loc="upper right", ncol=2)

    ax_xyz = fig.add_subplot(1, ncols, 2, projection="3d")
    ax_xyz.set_title(f"Loop {loop_idx} - XYZ samples")
    for i, (_, xyz) in enumerate(he_data):
        c = colors[i]
        ax_xyz.scatter(xyz[:, 0, 0], xyz[:, 0, 1], xyz[:, 0, 2],
                       color=c, s=20, depthshade=False, zorder=4)
        if xyz.shape[1] > 1:
            pts = xyz[:, 1:, :].reshape(-1, 3)
            ax_xyz.scatter(pts[:, 0], pts[:, 1], pts[:, 2],
                           color=c, s=4, alpha=0.3, depthshade=False)
    ax_xyz.set_xlabel("X")
    ax_xyz.set_ylabel("Y")
    ax_xyz.set_zlabel("Z")

    if has_grid:
        ax_surf = fig.add_subplot(1, ncols, 3, projection="3d")
        ax_surf.set_title(f"Loop {loop_idx} - surface grid")
        gx, gy, gz = grid_xyz[:, :, 0], grid_xyz[:, :, 1], grid_xyz[:, :, 2]
        ax_surf.plot_surface(gx, gy, gz, alpha=0.7, cmap="viridis",
                             linewidth=0.3, edgecolor="k")
        ax_surf.scatter(gx.ravel(), gy.ravel(), gz.ravel(), color="k", s=8, zorder=5)
        ax_surf.set_xlabel("X")
        ax_surf.set_ylabel("Y")
        ax_surf.set_zlabel("Z")

    plt.tight_layout()
    out = os.path.join(debug_dir, f"loop{loop_idx:03d}.png")
    plt.savefig(out, dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved: {out}")


def _edge_inner_outer_value(flag):
    if isinstance(flag, torch.Tensor):
        return int(flag.item())
    return int(flag) if flag else 0


def _build_face_uv(loop, grid_size=16, debug_dir=None, loop_idx=0):
    """Build a TopoDS_Face using UV-derived B-spline surface + original 3D edges.

    OCC auto-computes pcurves via ShapeFix_Edge.FixAddPCurve.
    Returns (face, inner_vote) or (None, 0).
    """
    uv_list, xyz_list = [], []
    he_data = []
    inner_vote = 0

    for he in loop:
        inner_vote += _edge_inner_outer_value(he.edge_inner_outer)

        if he.curve_samples is None or he.uv_samples is None:
            continue

        xyz = he.curve_samples.numpy() if isinstance(he.curve_samples, torch.Tensor) \
            else np.asarray(he.curve_samples)
        uv = he.uv_samples.numpy() if isinstance(he.uv_samples, torch.Tensor) \
            else np.asarray(he.uv_samples)

        he_data.append((uv, xyz))
        uv_list.append(uv.reshape(-1, 2))
        xyz_list.append(xyz.reshape(-1, 3))

    if not uv_list:
        print("  No UV data - cannot fit surface")
        return None, 0

    uv_all = np.concatenate(uv_list)
    xyz_all = np.concatenate(xyz_list)

    if len(uv_all) < 4:
        print("  Too few UV-XYZ pairs")
        return None, 0

    uv_min = uv_all.min(axis=0)
    uv_max = uv_all.max(axis=0)
    uv_range = uv_max - uv_min
    uv_range[uv_range < 1e-12] = 1.0
    uv_all_norm = (uv_all - uv_min) / uv_range

    surface, grid_xyz, u_lin, v_lin = _fit_bspline_surface(
        uv_all_norm, xyz_all, grid_size=grid_size,
    )

    if debug_dir is not None:
        he_data_norm = [(( uv - uv_min) / uv_range, xyz) for uv, xyz in he_data]
        _visualize_loop_samples(loop_idx, he_data_norm, u_lin, v_lin, grid_xyz, debug_dir)

    if surface is None:
        print("  Surface fitting failed")
        return None, 0

    wire_builder = BRepBuilderAPI_MakeWire()
    for he in loop:
        if he.edge is None:
            continue
        orig_edge = he.edge
        if orig_edge.Orientation() == TopAbs_REVERSED:
            wire_builder.Add(topods.Edge(orig_edge.Reversed()))
        else:
            wire_builder.Add(orig_edge)

    if not wire_builder.IsDone():
        print("  Wire construction failed")
        return None, 0

    wire = wire_builder.Wire()
    wf = ShapeFix_Wire()
    wf.Load(wire)
    wf.Perform()
    wire = wf.Wire()

    try:
        face_builder = BRepBuilderAPI_MakeFace(surface, wire)
        if not face_builder.IsDone():
            print(f"  MakeFace failed (error: {face_builder.Error()})")
            try:
                fb = BRepBuilderAPI_MakeFace(wire)
                if fb.IsDone():
                    return fb.Face(), inner_vote
            except Exception:
                pass
            return None, 0
        face = face_builder.Face()
    except Exception as e:
        print(f"  MakeFace exception: {e}")
        return None, 0

    fix_wires(face)
    add_pcurves_to_edges(face)
    fix_wires(face)
    face = fix_face(face)

    if not BRepCheck_Analyzer(face, False).IsValid():
        print(f"  WARNING: face {loop_idx} invalid after construction, returning anyway")

    return face, inner_vote


def create_faces_from_loops_uv(loops, debug_dir=None):
    """Build faces from all loops using UV surface + pcurve approach.

    Returns (outer_faces, inner_loops, []).
    """
    outer_faces = []
    inner_loops = []

    for idx, loop in enumerate(loops):
        # print(f"  Loop {idx}: {len(loop)} half-edges")
        face, inner_vote = _build_face_uv(loop, debug_dir=debug_dir, loop_idx=idx)

        if face is not None:
            if inner_vote < len(loop) // 2:
                outer_faces.append(face)
            else:
                inner_loops.append(loop)
        else:
            print(f"  -> Failed to create face for loop {idx}")

    print(f"Created {len(outer_faces)} outer faces, {len(inner_loops)} inner loops")
    return outer_faces, inner_loops, []


# ---------------------------------------------------------------------------
# Unified pipeline
# ---------------------------------------------------------------------------

def process_and_export_model(bin_file, output_dir, mode="filling", debug=False,
                             export_obj=False):
    """Full pipeline: load graph -> build half-edges -> extract faces -> export.

    Args:
        bin_file:   Path to a .bin DGL graph file.
        output_dir: Directory to write STEP and STL outputs.
        mode:       Surface construction mode, one of:
                      * ``"filling"`` - default; ``BRepFill_Filling`` with
                        Voronoi interior point constraints.
                      * ``"uv"``      - reuse the UV samples stored in the
                        graph (requires ``graph.edata["uv"]``) and fit a
                        single B-spline surface per face.
                      * ``"unwrap"``  - LSCM-conformally unwrap the welded
                        per-face VHP patch strip to obtain UV samples on the
                        fly, then reuse the UV pipeline.  No UV is required
                        on the input graph.
        debug:      If True and ``mode != "filling"``, write per-loop debug PNGs.
        export_obj: If True (filling mode only), also export per-edge VHP
                    sample grids as a quad-mesh OBJ for visualization.
    """
    if mode not in ("filling", "uv", "unwrap"):
        raise ValueError(f"Unknown mode {mode!r}; expected filling/uv/unwrap")

    use_uv_pipeline = mode in ("uv", "unwrap")
    stem = os.path.basename(bin_file).replace(".bin", "")
    output_file = os.path.join(output_dir, stem + ".step")

    # 1. Load graph
    graph = load_graph(bin_file)

    if mode == "uv" and "uv" not in graph.edata:
        print(f"ERROR: {bin_file} has no UV data. Re-run VHP_sampling with record_uv=True.")
        return

    # # 2. De-normalize
    # graph = inverse_process_graph(graph)

    # 3. Build half-edge structure
    vertices, halfedges, edge_map = build_halfedge_structure(graph)

    if mode == "uv":
        halfedges = create_halfedges_with_uv(graph, vertices, halfedges, edge_map)
    else:
        # Both "filling" and "unwrap" start from the no-UV factory; the
        # "unwrap" mode populates ``he.uv_samples`` later from the LSCM solve.
        halfedges = create_halfedges(graph, vertices, halfedges, edge_map)

    # 4. Build next/prev connectivity
    build_edge_connections(list(vertices.values()))

    # 5. Extract loops
    loops = extract_loops(halfedges)
    if loops is None:
        print("No loops found - skipping.")
        return

    # Optional: dump VHP sample grids as an OBJ quad mesh, grouped by loop
    # (one face per loop), so patches can be split by face downstream.
    if export_obj and mode == "filling":
        os.makedirs(output_dir, exist_ok=True)
        obj_file = os.path.join(output_dir, stem + "_patches.obj")
        export_vhp_patches_obj(loops, obj_file)

    # if not is_all_simple_loops(loops):
    #     print(f"Complex loops detected - skipping: {stem}")
    #     return

    # 5.5  Compute UV via LSCM unwrap if requested
    if mode == "unwrap":
        attach_unwrap_uv_to_loops(loops)

    # 6. Create faces
    if use_uv_pipeline:
        debug_dir = None
        if debug:
            debug_dir = os.path.join(output_dir, stem + "_debug")
            os.makedirs(debug_dir, exist_ok=True)
        outer_faces, inner_loops, _ = create_faces_from_loops_uv(loops, debug_dir=debug_dir)
    else:
        outer_faces, inner_loops, _ = create_faces_from_loops(loops)

    if not outer_faces:
        print("No faces created - skipping.")
        return

    # 7. Match inner loops to outer faces and rebuild with holes
    matched_pairs, _ = match_inner_wires_to_faces(
        outer_faces, inner_loops, distance_threshold=5e-2,
    )
    new_faces = create_faces_with_inner_loops(outer_faces, matched_pairs)
    os.makedirs(output_dir, exist_ok=True)

    # 8. Sew once (shared by STEP and STL so they represent the same shape)
    sew_tol = 0.01 if use_uv_pipeline else 0.0001
    sewn = sew_faces(new_faces, sew_tol)

    checker = BRepCheck_Analyzer(sewn)
    if checker.IsValid():
        print("Sewn shape is valid.")
    else:
        print("WARNING: sewn shape is invalid.")

    # 9. Export STEP and STL from the same sewn shape
    export_to_step(sewn, output_file)

    stl_file = output_file.rsplit(".", 1)[0] + ".stl"
    export_to_stl(sewn, stl_file)
    print(f"Export complete: {stl_file}")


# ---------------------------------------------------------------------------
# Batch / parallel processing
# ---------------------------------------------------------------------------

def _process_file_with_timeout(args, timeout_seconds=120):
    """Process a single file with a SIGALRM-based timeout."""
    bin_file, output_subdir, mode, debug, export_obj = args

    def _timeout_handler(_signum, _frame):
        raise TimeoutError(f"Timed out processing {bin_file}")

    try:
        signal.signal(signal.SIGALRM, _timeout_handler)
        signal.alarm(timeout_seconds)

        process_and_export_model(
            bin_file, output_subdir,
            mode=mode, debug=debug, export_obj=export_obj,
        )

        signal.alarm(0)
        return bin_file, True, None
    except TimeoutError as e:
        return bin_file, False, str(e)
    except Exception as e:
        return bin_file, False, str(e)
    finally:
        signal.alarm(0)


def process_directory_parallel(input_dir, output_dir, num_processes=8,
                               mode="filling", debug=False, export_obj=False):
    """Process all .bin files in parallel with per-file timeouts."""
    os.makedirs(output_dir, exist_ok=True)

    tasks = []
    for root, _dirs, files in os.walk(input_dir):
        for file in files:
            if not file.endswith('.bin'):
                continue
            bin_file = os.path.join(root, file)
            rel_path = os.path.relpath(root, input_dir)
            output_subdir = os.path.join(output_dir, rel_path)
            tasks.append((bin_file, output_subdir, mode, debug, export_obj))

    random.shuffle(tasks)

    with mp.Pool(processes=num_processes) as pool:
        results = pool.map(_process_file_with_timeout, tasks)

    success  = sum(1 for _, ok, _   in results if ok)
    timeouts = sum(1 for _, ok, msg in results if not ok and msg and "Timed out" in msg)
    errors   = sum(1 for _, ok, msg in results if not ok and (msg is None or "Timed out" not in msg))

    for bin_file, ok, msg in results:
        if not ok:
            label = "Skipped" if "Timed out" in (msg or "") else "Error"
            print(f"{label} {bin_file}: {msg}")

    print(f"Done: {success} succeeded, {timeouts} timed out, {errors} errors")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Graph-to-STEP Converter")
    parser.add_argument("--input", "-i", type=str, required=True,
                        help="Path to a single .bin file or a directory of .bin files")
    parser.add_argument("--output", "-o", type=str, default="output_step",
                        help="Output directory (default: output_step)")
    parser.add_argument("--parallel", "-p", type=int, default=0,
                        help="Number of parallel processes (0 = sequential, default: 0)")
    parser.add_argument(
        "--mode", type=str, default="filling",
        choices=["filling", "uv", "unwrap"],
        help="Surface construction mode: "
             "filling (BRepFill_Filling, default), "
             "uv (reuse graph.edata['uv']), "
             "unwrap (LSCM-conformal unwrap of the welded patch strip)",
    )
    parser.add_argument("--use-uv", action="store_true",
                        help="(Deprecated) shortcut for '--mode uv'")
    parser.add_argument("--no-debug", action="store_true",
                        help="Disable per-loop debug PNG exports "
                             "(uv / unwrap modes only)")
    parser.add_argument("--export-obj", action="store_true",
                        help="Also dump per-edge VHP sample grids as an OBJ "
                             "quad mesh for visualization (filling mode only)")
    args = parser.parse_args()

    mode = "uv" if args.use_uv else args.mode
    debug      = not args.no_debug
    export_obj = args.export_obj

    if os.path.isfile(args.input) and args.input.endswith(".bin"):
        os.makedirs(args.output, exist_ok=True)
        process_and_export_model(
            args.input, args.output,
            mode=mode, debug=debug, export_obj=export_obj,
        )

    elif os.path.isdir(args.input):
        if args.parallel > 0:
            process_directory_parallel(
                args.input, args.output,
                num_processes=args.parallel,
                mode=mode, debug=debug, export_obj=export_obj,
            )
        else:
            os.makedirs(args.output, exist_ok=True)
            for root, _dirs, files in os.walk(args.input):
                for f in files:
                    if not f.endswith(".bin"):
                        continue
                    bin_path = os.path.join(root, f)
                    rel = os.path.relpath(root, args.input)
                    out_sub = os.path.join(args.output, rel)
                    os.makedirs(out_sub, exist_ok=True)
                    try:
                        process_and_export_model(
                            bin_path, out_sub,
                            mode=mode, debug=debug, export_obj=export_obj,
                        )
                    except Exception as e:
                        print(f"Error processing {bin_path}: {e}")
    else:
        print(f"Error: '{args.input}' is not a valid .bin file or directory.")
