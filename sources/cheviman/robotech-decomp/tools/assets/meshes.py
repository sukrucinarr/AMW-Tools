"""The game's meshes (vcMesh, class 0x06, version 18) as glTF 2.0, and back to the game's bytes.

    py -3.14 tools/assets/meshes.py            every mesh to assets/meshes/<container>/<name>.gltf
    py -3.14 tools/assets/meshes.py --check    the records rebuilt from those files, against the game's

A mesh's record, after the header vc2 reads (vcMesh_Load 0x13FE80; every value little-endian):

    u32 flags            1: skinned (the skinning tables stand for the vertices), 2: morph frames,
                         0: plain vertices. No other value in the game
    u32 slots            the materials the mesh is drawn with. The mesh names none: its object does
    u32 lods             the levels of detail
    u32 range_count      slots * lods
    u32 sub_objects
    u32 triangles        the collision triangles (the loader's "data records")
    f32 lod_distance[4]  the distance up to which each level is drawn; -1: no limit, then 0
    f32 box[6]           the vertices' box, min xyz and max xyz (of every frame for a morph)
    f32 sub_box[6]       a second box, around the sub-objects; +FLT_MAX / -FLT_MAX when it is empty

    sub_objects times, 0x80 bytes (MeshReadSubObjectList 0x13FE20): a named box or point of the model
    ("..._BB01" boxes, "... left", "target", "node01"...):
        char name[32]    the rest 0
        s32  parent      -1 in all
        u32              a word nothing here names, 0 in all
        f32  box[6]      min xyz, max xyz, in the sub-object's space
        f32  matrix[16]  its place in the mesh's: rows, the translation in the last (glTF's order)

    triangles times, 0x94 bytes (MeshReadData 0x12A3B0), all f32: a triangle to collide with
        vertex[3][3]
        normal[3], d            its plane: normal . vertex = d
        3 x (normal[3], d)      the planes through its edges 0-1, 1-2, 2-0, perpendicular to it
        direction[3][3]         the unit vectors of those edges
        length[3]               their lengths

    the chunk: "VC \\x1a", u32 3, u32 end (the record's) (vcMesh_LoadChunk 0x145B90)
    u32 vertex_flags     4: a colour per vertex and no normal, 8: texture coordinates; the loader
                         tests no other. 3, 5, 11, 13 for plain meshes, 11 for morphs, 11 or 8 skinned
    u32 vertex_count
    u32 triangle_count
    u32 uv_sets          1 with vertex_flags 8, else 0
    u16 index[triangle_count * 3]     no padding after them
    range_count times, lod by lod and in each slot by slot, one after the other with no gap:
        u32 first_vertex, u32 first_index, u32 vertex_count, u32 triangle_count, u32 index_count
        (its indices count from its first vertex; a slot a lod does not use has an empty range)

    flags 0:
        u32 size         the bytes that follow
        vertex_count times, 0x20 bytes: f32 position[3], f32 normal[3], f32 uv[2]
        or with vertex_flags 4, 0x18:   f32 position[3], u32 colour (D3DCOLOR: bytes b g r a), f32 uv[2]
        (the uv is there without vertex_flags 8 too, 0)
    flags 1:
        u32 one_bone_count, u32 two_bone_count
        range_count times: u32 one_bone_count, u32 first_one_bone, u32 two_bone_count, u32 first_two_bone
        u32 target[vertex_count]    range by range, for its one-bone vertices and then its two-bone
                                    ones, the range's vertices each one gives its position to
        one_bone_count times, 0x20: f32 position[3], f32 normal[3] (in the bone's space), u32 bone,
                                    u32 targets
        two_bone_count times, 0x40: f32 position[3] in the first bone's space, f32 position[3] in the
                                    second's, f32 normal[3], f32 normal[3], u32 bone, u32 bone,
                                    u32 targets, f32 weight (which bone's is not checked here)
        with vertex_flags 8: f32 uv[vertex_count * uv_sets][2]
        with vertex_flags 4: u32 colour[vertex_count] (no skinned mesh of the game has it)
    flags 2:
        u32              a word nothing here names: 1 or 4
        u32 frames
        u32 vertex_count again
        f32              a number nothing here names: 1.0 in all
        frames times, vertex_count times, 0x18: f32 position[3], f32 normal[3]
        vertex_count times, 0xC: u32 colour, f32 uv[2]
    0s up to a multiple of 4

The glTF file (one, its buffer inside as a data URI) has a mesh for each lod, a scene for each lod, a
primitive for each range that is not empty with its slot as `material`, and the sub-objects as nodes
with their matrix. `--check` reads the vertices, indices and ranges back from the primitives, the
sub-objects from the nodes, and the rest from `extras.vcMesh`:

    flags, lod_distances, box, sub_box, vertex_flags, uv_sets, chunk_version
    collision    the triangles, by field
    skin         for each range its one_bone and two_bones vertices with their targets. A skinned
                 mesh's POSITION and NORMAL are those in the (first) bone's space, there to look at:
                 the skeleton is the object's, not the mesh's
    morph        word, number, and the accessors with every frame's positions and normals. The
                 primitives hold frame 0 and the other frames as morph targets (differences), there
                 for the tools: the frames read back are the accessors'

A number of an `extras` that is not finite is written "0x" and its eight hex digits.
"""
import base64, collections, json, os, struct, sys, time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc2

MESH = vc2.CLASS_NUMBER["vcMesh"]
VERTEX = np.dtype([("position", "<f4", 3), ("normal", "<f4", 3), ("uv", "<f4", 2)])
VERTEX_COLOUR = np.dtype([("position", "<f4", 3), ("colour", "<u4"), ("uv", "<f4", 2)])
FRAME_VERTEX = np.dtype([("position", "<f4", 3), ("normal", "<f4", 3)])
MORPH_VERTEX = np.dtype([("colour", "<u4"), ("uv", "<f4", 2)])
ONE_BONE = np.dtype([("position", "<f4", 3), ("normal", "<f4", 3), ("bone", "<u4"), ("targets", "<u4")])
TWO_BONES = np.dtype([("positions", "<f4", (2, 3)), ("normals", "<f4", (2, 3)), ("bones", "<u4", 2),
                      ("targets", "<u4"), ("weight", "<f4")])
SUB_OBJECT = np.dtype([("name", "S32"), ("parent", "<i4"), ("word", "<u4"), ("box", "<f4", 6),
                       ("matrix", "<f4", 16)])
TRIANGLE = np.dtype([("vertices", "<f4", (3, 3)), ("plane", "<f4", 4), ("edge_planes", "<f4", (3, 4)),
                     ("edge_directions", "<f4", (3, 3)), ("edge_lengths", "<f4", 3)])
FLOAT, USHORT, UBYTE = 5126, 5123, 5121
COMPONENT = {FLOAT: "<f4", USHORT: "<u2", UBYTE: "u1", 5125: "<u4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


class Mesh:
    """A mesh's record: flags, slots, lods, lod_distances, box, sub_box, subs (SUB_OBJECT), collision
    (TRIANGLE), chunk_version, vertex_flags, uv_sets, indices, ranges (n by 5), and by its flags
    positions / normals / colours / uvs (flags 0), skin (for each range its ONE_BONE, TWO_BONES and
    targets) with uvs / colours (flags 1), morph_word, morph_number, positions and normals frames by
    vertices, colours, uvs (flags 2)."""
    positions = normals = colours = uvs = skin = None


def parse(d, r):
    """The mesh of the record r of the file d. Raises when what it reads does not end at the record's."""
    m, p = Mesh(), r.payload
    m.flags, m.slots, m.lods, nr, nsub, ntri = struct.unpack_from("<6I", d, p)
    if m.flags not in (0, 1, 2) or nr != m.slots * m.lods:
        raise ValueError("flags %d, %d ranges for %d slots and %d lods" % (m.flags, nr, m.slots, m.lods))
    m.lod_distances, m.box, m.sub_box = (np.frombuffer(d, "<f4", n, p + o) for n, o in ((4, 24), (6, 40), (6, 64)))
    p += 88
    m.subs = np.frombuffer(d, SUB_OBJECT, nsub, p)
    p += nsub * 0x80
    m.collision = np.frombuffer(d, TRIANGLE, ntri, p)
    p += ntri * 0x94
    m.chunk_at = p - r.payload
    m.chunk_version, p, chunk_end = vc2.chunk(d, p)
    m.vertex_flags, nv, nt, m.uv_sets = struct.unpack_from("<4I", d, p)
    if chunk_end != r.end or m.uv_sets != (1 if m.vertex_flags & 8 else 0):
        raise ValueError("the chunk ends at 0x%X, %d uv sets with vertex flags %d" % (chunk_end, m.uv_sets, m.vertex_flags))
    p += 16
    m.indices = np.frombuffer(d, "<u2", nt * 3, p)
    p += nt * 6
    m.ranges = np.frombuffer(d, "<u4", nr * 5, p).reshape(nr, 5)
    p += nr * 20
    at = [0, 0]
    for fv, fi, vc, tc, ic in m.ranges.tolist():
        if [fv, fi] != at or ic != tc * 3:
            raise ValueError("a range out of its place")
        at = [fv + vc, fi + ic]
    if at != [nv, nt * 3]:
        raise ValueError("the ranges do not cover the mesh")
    if m.flags == 0:
        kind = VERTEX_COLOUR if m.vertex_flags & 4 else VERTEX
        if struct.unpack_from("<I", d, p)[0] != nv * kind.itemsize:
            raise ValueError("the vertices' size")
        v = np.frombuffer(d, kind, nv, p + 4)
        p += 4 + nv * kind.itemsize
        m.positions, m.uvs = v["position"], v["uv"]
        if m.vertex_flags & 4:
            m.colours = v["colour"]
        else:
            m.normals = v["normal"]
    elif m.flags == 1:
        n_one, n_two = struct.unpack_from("<2I", d, p)
        counts = np.frombuffer(d, "<u4", nr * 4, p + 8).reshape(nr, 4).tolist()
        p += 8 + nr * 16
        targets = np.frombuffer(d, "<u4", nv, p)
        p += nv * 4
        one = np.frombuffer(d, ONE_BONE, n_one, p)
        p += n_one * 0x20
        two = np.frombuffer(d, TWO_BONES, n_two, p)
        p += n_two * 0x40
        m.skin, at, t = [], [0, 0], 0
        for (fv, fi, vc, tc, ic), (c1, f1, c2, f2) in zip(m.ranges.tolist(), counts):
            if [f1, f2] != at:
                raise ValueError("a range's skin out of its place")
            a, b = one[f1:f1 + c1], two[f2:f2 + c2]
            n = int(a["targets"].sum()) + int(b["targets"].sum())
            if n != vc or (n and int(targets[t:t + n].max()) >= vc):
                raise ValueError("a range's skin does not cover its vertices")
            m.skin.append((a, b, targets[t:t + n]))
            at, t = [f1 + c1, f2 + c2], t + n
        if at != [n_one, n_two]:
            raise ValueError("the ranges do not cover the skin")
        if m.vertex_flags & 8:
            m.uvs = np.frombuffer(d, "<f4", nv * 2, p).reshape(nv, 2)
            p += nv * 8
        if m.vertex_flags & 4:
            m.colours = np.frombuffer(d, "<u4", nv, p)
            p += nv * 4
    else:
        m.morph_word, frames, again = struct.unpack_from("<3I", d, p)
        m.morph_number = np.frombuffer(d, "<f4", 1, p + 12)
        if again != nv:
            raise ValueError("the morph's vertex count")
        v = np.frombuffer(d, FRAME_VERTEX, frames * nv, p + 16).reshape(frames, nv)
        p += 16 + frames * nv * 0x18
        m.positions, m.normals = v["position"], v["normal"]
        v = np.frombuffer(d, MORPH_VERTEX, nv, p)
        p += nv * 0xC
        m.colours, m.uvs = v["colour"], v["uv"]
    end = (p + 3) & ~3
    if end != r.end or d[p:end].strip(b"\0"):
        raise ValueError("read to 0x%X of 0x%X" % (end, r.end))
    return m


def build(m):
    """The record of the mesh m, from after its header: (the bytes, where in them the chunk's end goes:
    an offset in the file, so the record's place decides it)."""
    nv, nr = int(m.ranges[:, 2].sum()), len(m.ranges)
    out = [struct.pack("<6I", m.flags, m.slots, m.lods, nr, len(m.subs), len(m.collision)),
           m.lod_distances.astype("<f4").tobytes(), m.box.astype("<f4").tobytes(), m.sub_box.astype("<f4").tobytes(),
           m.subs.tobytes(), m.collision.tobytes()]
    chunk_at = sum(len(b) for b in out)
    out += [b"VC \x1a", struct.pack("<II", m.chunk_version, 0),
            struct.pack("<4I", m.vertex_flags, nv, len(m.indices) // 3, m.uv_sets),
            m.indices.astype("<u2").tobytes(), m.ranges.astype("<u4").tobytes()]
    if m.flags == 0:
        v = np.zeros(nv, VERTEX_COLOUR if m.vertex_flags & 4 else VERTEX)
        v["position"], v["uv"] = m.positions, m.uvs
        if m.vertex_flags & 4:
            v["colour"] = m.colours
        else:
            v["normal"] = m.normals
        out += [struct.pack("<I", v.nbytes), v.tobytes()]
    elif m.flags == 1:
        counts, at = [], [0, 0]
        for a, b, t in m.skin:
            counts.append((len(a), at[0], len(b), at[1]))
            at = [at[0] + len(a), at[1] + len(b)]
        out += [struct.pack("<2I", *at), np.array(counts, "<u4").tobytes()]
        out += [t.astype("<u4").tobytes() for a, b, t in m.skin]
        out += [a.tobytes() for a, b, t in m.skin] + [b.tobytes() for a, b, t in m.skin]
        if m.vertex_flags & 8:
            out.append(m.uvs.astype("<f4").tobytes())
        if m.vertex_flags & 4:
            out.append(m.colours.astype("<u4").tobytes())
    else:
        frames = len(m.positions)
        v = np.zeros((frames, nv), FRAME_VERTEX)
        v["position"], v["normal"] = m.positions, m.normals
        c = np.zeros(nv, MORPH_VERTEX)
        c["colour"], c["uv"] = m.colours, m.uvs
        out += [struct.pack("<3I", m.morph_word, frames, nv), m.morph_number.astype("<f4").tobytes(),
                v.tobytes(), c.tobytes()]
    raw = b"".join(out)
    return raw + b"\0" * (-len(raw) & 3), chunk_at + 8


# ---- numbers in the JSON ----

def numbers(a):
    """The float32s of a as the JSON's: the shortest decimal that reads back to the same float32, in
    lists the shape of a; the ones that are not finite as "0x" and their bits."""
    a = np.ascontiguousarray(a, "<f4")
    flat = [float(s) for s in a.ravel().astype("U32").tolist()]
    if not np.isfinite(a).all():
        flat = [x if x - x == 0 else "0x%08X" % bits for x, bits in zip(flat, a.ravel().view("<u4").tolist())]
    for width in reversed(a.shape[1:]):
        flat = [flat[i:i + width] for i in range(0, len(flat), width)]
    return flat


def floats(listed, shape=None):
    """What `numbers` wrote, as float32s."""
    flat = np.array(listed, dtype=object).ravel().tolist() if listed else []
    if any(isinstance(x, str) for x in flat):
        a = np.array([int(x, 16) if isinstance(x, str) else struct.unpack("<I", struct.pack("<f", x))[0]
                      for x in flat], "<u4").view("<f4")
    else:
        a = np.array(flat, "<f4")
    return a.reshape(shape) if shape else a


def rgba(colours):
    """D3DCOLORs (in memory b g r a) as glTF's bytes r g b a, and back: the swap is its own inverse."""
    return np.ascontiguousarray(np.ascontiguousarray(colours, "<u4").view("u1").reshape(-1, 4)[:, [2, 1, 0, 3]])


# ---- the glTF file ----

class Buffer:
    """A glTF file's one buffer as it is made: the views and the accessors over them."""

    def __init__(self):
        self.data, self.views, self.accessors = bytearray(), [], []

    def view(self, a, target=34962):
        """a's bytes as a view (34962: vertices, 34963: indices, None: neither); its number."""
        raw = np.ascontiguousarray(a).tobytes()
        self.data += b"\0" * (-len(self.data) & 3)
        v = {"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw)}
        if target:
            v["target"] = target
        self.data += raw
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, view, first, count, component, kind, source=None, normalized=False):
        """`count` elements of a view from its element `first`; `source`: the array they are of, for
        the min and max glTF wants of positions. The accessor's number."""
        size = np.dtype(COMPONENT[component]).itemsize * WIDTH[kind]
        a = {"bufferView": view, "byteOffset": first * size, "componentType": component, "count": count, "type": kind}
        if normalized:
            a["normalized"] = True
        if source is not None:
            part = source[first:first + count]
            a["min"], a["max"] = np.nanmin(part, axis=0).tolist(), np.nanmax(part, axis=0).tolist()
        self.accessors.append(a)
        return len(self.accessors) - 1


def to_gltf(m, name):
    """The mesh m as a glTF file's text."""
    b, x = Buffer(), collections.OrderedDict()
    nv = int(m.ranges[:, 2].sum())
    x["flags"] = m.flags
    x["lod_distances"], x["box"], x["sub_box"] = numbers(m.lod_distances), numbers(m.box), numbers(m.sub_box)
    x["chunk_version"], x["vertex_flags"], x["uv_sets"] = m.chunk_version, m.vertex_flags, m.uv_sets
    if len(m.collision):
        x["collision"] = [dict(zip(TRIANGLE.names, row)) for row in
                          zip(*(numbers(m.collision[f]) for f in TRIANGLE.names))]
    deltas = None
    if m.flags == 0:
        positions, normals = m.positions, m.normals
    elif m.flags == 2:
        frames = len(m.positions)
        positions, normals = m.positions[0], m.normals[0]
        all_p = b.view(m.positions, None if frames > 1 else 34962)
        all_n = b.view(m.normals, None if frames > 1 else 34962)
        x["morph"] = {"word": m.morph_word, "number": numbers(m.morph_number)[0], "frames": frames,
                      "positions": b.accessor(all_p, 0, frames * nv, FLOAT, "VEC3"),
                      "normals": b.accessor(all_n, 0, frames * nv, FLOAT, "VEC3")}
        if frames > 1:
            deltas = (m.positions[1:] - positions, m.normals[1:] - normals)
            delta_views = (b.view(deltas[0]), b.view(deltas[1]))
    else:
        positions, normals, x["skin"] = np.zeros((nv, 3), "<f4"), np.zeros((nv, 3), "<f4"), []
        for (fv, fi, vc, tc, ic), (one, two, targets) in zip(m.ranges.tolist(), m.skin):
            split = np.cumsum(np.concatenate([one["targets"], two["targets"]])).tolist()
            lists = [t.tolist() for t in np.split(targets, split[:-1])] if split else []
            x["skin"].append({
                "one_bone": [{"position": p, "normal": n, "bone": bone, "vertices": t} for p, n, bone, t in
                             zip(numbers(one["position"]), numbers(one["normal"]), one["bone"].tolist(), lists)],
                "two_bones": [{"positions": p, "normals": n, "bones": bones, "weight": w, "vertices": t}
                              for p, n, bones, w, t in
                              zip(numbers(two["positions"]), numbers(two["normals"]), two["bones"].tolist(),
                                  numbers(two["weight"]), lists[len(one):])]})
            counts = np.concatenate([one["targets"], two["targets"]])
            positions[fv + targets] = np.repeat(np.concatenate([one["position"], two["positions"][:, 0]]), counts, axis=0)
            normals[fv + targets] = np.repeat(np.concatenate([one["normal"], two["normals"][:, 0]]), counts, axis=0)
    views = {}
    if m.flags != 2 or len(m.positions) > 1:
        views["POSITION"] = b.view(positions)
        if normals is not None:
            views["NORMAL"] = b.view(normals)
    else:
        views["POSITION"], views["NORMAL"] = all_p, all_n
    if m.uvs is not None:
        views["TEXCOORD_0"] = b.view(m.uvs)
    if m.colours is not None:
        views["COLOR_0"] = b.view(rgba(m.colours))
    index_view = b.view(m.indices, 34963) if len(m.indices) else None
    meshes, ranges = [], m.ranges.tolist()
    for lod in range(m.lods):
        primitives = []
        for slot in range(m.slots):
            fv, fi, vc, tc, ic = ranges[lod * m.slots + slot]
            if not vc:
                continue
            a = {"POSITION": b.accessor(views["POSITION"], fv, vc, FLOAT, "VEC3", positions)}
            if "NORMAL" in views:
                a["NORMAL"] = b.accessor(views["NORMAL"], fv, vc, FLOAT, "VEC3")
            if "TEXCOORD_0" in views:
                a["TEXCOORD_0"] = b.accessor(views["TEXCOORD_0"], fv, vc, FLOAT, "VEC2")
            if "COLOR_0" in views:
                a["COLOR_0"] = b.accessor(views["COLOR_0"], fv, vc, UBYTE, "VEC4", normalized=True)
            primitive = {"attributes": a, "material": slot, "mode": 4}
            if ic:
                primitive["indices"] = b.accessor(index_view, fi, ic, USHORT, "SCALAR")
            if deltas:
                first = np.arange(len(deltas[0])) * nv + fv
                flat = deltas[0].reshape(-1, 3)
                primitive["targets"] = [
                    {"POSITION": b.accessor(delta_views[0], int(f), vc, FLOAT, "VEC3", flat),
                     "NORMAL": b.accessor(delta_views[1], int(f), vc, FLOAT, "VEC3")} for f in first]
            primitives.append(primitive)
        meshes.append({"name": name if not lod else "%s lod %d" % (name, lod), "primitives": primitives})
    nodes = [{"name": mesh["name"], "mesh": i} for i, mesh in enumerate(meshes)]
    scenes = [{"name": "lod %d" % i, "nodes": [i]} for i in range(m.lods)]
    for s in m.subs:
        scenes[0]["nodes"].append(len(nodes))
        nodes.append({"name": s["name"].decode("latin-1"), "matrix": numbers(s["matrix"]),
                      "extras": {"vcMesh": "sub_object", "parent": int(s["parent"]), "word": int(s["word"]),
                                 "box": numbers(s["box"])}})
    g = collections.OrderedDict()
    g["asset"] = {"version": "2.0", "generator": "tools/assets/meshes.py"}
    g["extras"] = {"vcMesh": x}
    g["scene"], g["scenes"], g["nodes"], g["meshes"] = 0, scenes, nodes, meshes
    g["materials"] = [{"name": "slot %d" % i} for i in range(m.slots)]
    g["accessors"], g["bufferViews"] = b.accessors, b.views
    g["buffers"] = [{"byteLength": len(b.data),
                     "uri": "data:application/octet-stream;base64," + base64.b64encode(b.data).decode("ascii")}]
    return "{\n" + ",\n".join("%s: %s" % (json.dumps(k), json.dumps(v)) for k, v in g.items()) + "\n}\n"


def from_gltf(text):
    """The mesh of a glTF file `to_gltf` wrote (or one edited that keeps its shape)."""
    g = json.loads(text)
    x, m = g["extras"]["vcMesh"], Mesh()
    data = base64.b64decode(g["buffers"][0]["uri"].split(",", 1)[1])

    def array(number):
        a = g["accessors"][number]
        v = g["bufferViews"][a["bufferView"]]
        width = WIDTH[a["type"]]
        out = np.frombuffer(data, COMPONENT[a["componentType"]], a["count"] * width,
                            v.get("byteOffset", 0) + a.get("byteOffset", 0))
        return out if width == 1 else out.reshape(a["count"], width)

    m.flags, m.slots, m.lods = x["flags"], len(g["materials"]), len(g["meshes"])
    m.lod_distances, m.box, m.sub_box = floats(x["lod_distances"]), floats(x["box"]), floats(x["sub_box"])
    m.chunk_version, m.vertex_flags, m.uv_sets = x["chunk_version"], x["vertex_flags"], x["uv_sets"]
    subs = [n for n in g["nodes"] if n.get("extras", {}).get("vcMesh") == "sub_object"]
    m.subs = np.zeros(len(subs), SUB_OBJECT)
    for s, n in zip(m.subs, subs):
        s["name"], s["parent"], s["word"] = n["name"].encode("latin-1"), n["extras"]["parent"], n["extras"]["word"]
        s["box"], s["matrix"] = floats(n["extras"]["box"]), floats(n["matrix"])
    triangles = x.get("collision", [])
    m.collision = np.zeros(len(triangles), TRIANGLE)
    for f in TRIANGLE.names:
        m.collision[f] = floats([t[f] for t in triangles], (len(triangles),) + TRIANGLE[f].shape)
    # The ranges and what the primitives hold, lod by lod and slot by slot.
    ranges, parts, at = [], collections.defaultdict(list), [0, 0]
    for mesh in g["meshes"]:
        by_slot = {p["material"]: p for p in mesh["primitives"]}
        for slot in range(m.slots):
            p, vc, ic = by_slot.get(slot), 0, 0
            if p:
                for key, number in p["attributes"].items():
                    parts[key].append(array(number))
                vc = len(parts["POSITION"][-1])
                if "indices" in p:
                    parts["indices"].append(array(p["indices"]))
                    ic = len(parts["indices"][-1])
            ranges.append((at[0], at[1], vc, ic // 3, ic))
            at = [at[0] + vc, at[1] + ic]
    m.ranges = np.array(ranges, "<u4").reshape(-1, 5)
    whole = {key: np.concatenate(p) for key, p in parts.items()}
    m.indices = whole.get("indices", np.zeros(0, "<u2"))
    m.uvs = whole.get("TEXCOORD_0")
    if "COLOR_0" in whole:
        m.colours = rgba(whole["COLOR_0"].view("<u4")).view("<u4").ravel()
    if m.flags == 0:
        m.positions, m.normals = whole["POSITION"], whole.get("NORMAL")
    elif m.flags == 2:
        morph, nv = x["morph"], at[0]
        m.morph_word, m.morph_number = morph["word"], floats([morph["number"]])
        m.positions = array(morph["positions"]).reshape(morph["frames"], nv, 3)
        m.normals = array(morph["normals"]).reshape(morph["frames"], nv, 3)
    else:
        m.skin = []
        for s in x["skin"]:
            one, two = np.zeros(len(s["one_bone"]), ONE_BONE), np.zeros(len(s["two_bones"]), TWO_BONES)
            one["position"] = floats([v["position"] for v in s["one_bone"]], (len(one), 3))
            one["normal"] = floats([v["normal"] for v in s["one_bone"]], (len(one), 3))
            one["bone"] = [v["bone"] for v in s["one_bone"]]
            one["targets"] = [len(v["vertices"]) for v in s["one_bone"]]
            two["positions"] = floats([v["positions"] for v in s["two_bones"]], (len(two), 2, 3))
            two["normals"] = floats([v["normals"] for v in s["two_bones"]], (len(two), 2, 3))
            two["bones"] = np.array([v["bones"] for v in s["two_bones"]], "<u4").reshape(len(two), 2)
            two["weight"] = floats([v["weight"] for v in s["two_bones"]])
            two["targets"] = [len(v["vertices"]) for v in s["two_bones"]]
            targets = [t for v in s["one_bone"] + s["two_bones"] for t in v["vertices"]]
            m.skin.append((one, two, np.array(targets, "<u4")))
    return m


# ---- the two runs ----

def identity(d, r, m):
    """A record's bytes without the chunk's end, an offset in its file: what makes two the same mesh."""
    at = r.payload + m.chunk_at + 8
    return d[r.payload:at] + d[at + 4:r.end]


def extract():
    start = time.time()
    index = vc2.Index("meshes")
    count, written, kinds, failed = 0, 0, collections.Counter(), []
    for container, path in vc2.game_files():
        d = open(path, "rb").read()
        for r in vc2.records(d, cls=MESH):
            count += 1
            try:
                m = parse(d, r)
            except Exception as e:
                failed.append("%s 0x%X %s: %s" % (container, r.at, r.name, e))
                continue
            kinds[(m.flags, m.vertex_flags)] += 1
            rel, new = index.place(container, r, identity(d, r, m), ".gltf")
            if new:
                with open(index.path(rel), "w", encoding="utf-8", newline="\n") as f:
                    f.write(to_gltf(m, r.name))
                written += 1
    index.save()
    print("%d vcMesh records, %d read to their end, %d files in %s (%.0f s)" %
          (count, count - len(failed), written, index.root, time.time() - start))
    names = {0: "plain", 1: "skinned", 2: "morph"}
    for (flags, vertex_flags), n in sorted(kinds.items()):
        print("  %-8s vertex flags %2d: %5d" % (names[flags], vertex_flags, n))
    for line in failed:
        print("  NOT READ", line)
    return 1 if failed else 0


def check():
    start = time.time()
    lines = vc2.Index.load("meshes")
    paths, by_container = dict(vc2.game_files()), collections.defaultdict(list)
    for container, at, name, rel in lines:
        by_container[container].append((at, name, rel))
    rebuilt, same, failed = {}, 0, []
    for container, wanted in by_container.items():
        d = open(paths[container], "rb").read()
        for at, name, rel in wanted:
            r = vc2.record_at(d, at)
            try:
                if rel not in rebuilt:
                    with open(os.path.join(vc2.ASSETS, "meshes", *rel.split("/")), encoding="utf-8") as f:
                        rebuilt[rel] = build(from_gltf(f.read()))
                raw, end_at = rebuilt[rel]
            except Exception as e:
                failed.append("%s 0x%X %s (%s): %r" % (container, at, name, rel, e))
                continue
            raw = raw[:end_at] + struct.pack("<I", r.payload + len(raw)) + raw[end_at + 4:]
            game = d[r.payload:r.end]
            if raw == game:
                same += 1
            else:
                first = next((i for i, (a, b) in enumerate(zip(raw, game)) if a != b), min(len(raw), len(game)))
                failed.append("%s 0x%X %s (%s): differs at 0x%X, %d bytes for the game's %d" %
                              (container, at, name, rel, first, len(raw), len(game)))
    print("%d records rebuilt from %d files: %d identical, %d failed (%.0f s)" %
          (len(lines), len(rebuilt), same, len(failed), time.time() - start))
    for line in failed[:50]:
        print("  FAILED", line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv[1:] else extract())
