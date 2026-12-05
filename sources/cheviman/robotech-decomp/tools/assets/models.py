"""The models and what moves them, as text: vcMultiSub, vcMotionFiles, vcObject, vcMultiSubObject,
vcSceneExport and vcTerrain.

    py -3.14 tools/assets/models.py            extracts to assets/models/
    py -3.14 tools/assets/models.py --check    rebuilds every record from the texts: the game's bytes

Every record of these classes is read field by field, as its class's Load reads it, to exactly the `end`
of its header (vc2). An object reference inside one (vcObjectLoad, 0x110E90) is written as

    none                    u32 0
    ref vcMesh "name"       u32 1, s32 index: the index-th object the file has made so far, written by its
                            class and name (the first object of the file with them; `ref #12 ...` when it
                            is not the first)
    new vcMesh "name"       u32 1, s32 -1 and the whole record of a new object: its bytes belong to its
                            class's extractor, and the check takes them from the game's file

Floats are the repr of the float32 widened to a double, which gives the same 32 bits back (a NaN goes as
its bits, 0x...). A record's header is in its text: `guid` (the 16 bytes after the name: the same in every
copy of an asset), `record_flags`, `version`, and the `stamp` (the time of the export, a time_t: every
file's copy has its own, so a text several files share lists one per file under [stamps]).

vcMultiSub (0x0A, version 1; vcMultiSub_Load 0x13FA20) -- a model: a skeleton of nodes and the meshes that
hang from them.

    u32 node_count, u32 object_count, u32 point_count, u32 box_count   (the last two: 0x30 at most)
    node_count x 0x80     char name[0x3C]; s32 parent (-1: a root; always a node before it);
                          f32 matrix[16]: four rows, the last the position, against the parent
    object_count x        object reference (a vcMesh); u32 node (the node that draws it);
                          u32 material_count; material_count x object reference (vcMaterial)
    point_count x 0x80    char name[0x20]; u32 node; u32 word_24; f32 box_min[3], box_max[3];
                          f32 matrix[16]: the named places of the model ("gun right", "target", "damage1")
    box_count x 0x80      the same record: the hit boxes ("..._BB01")

vcMotionFiles (0x09, version 7; vcMotionFiles_Load 0x11D100) -- one animation of a skeleton.

    u32 frame_count, u32 track_count (one per node of the model), f32 frames_per_second, u32 word_04 (0),
    u32 animated_count, u32 key_count = track_count + (frame_count - 1) * animated_count
    track_count x s32     -1: the track keeps its first key; else its number among the animated ones
                          (in the game's files always 0, 1, 2... in the tracks' order)
    key_count x 0x20      a key: f32 rotation[4] (a unit quaternion x y z w), f32 translation[3], u32 0
                          first one per track (frame 0), then for each later frame one per animated track

    Nothing is compressed. A frame lasts 1 / frames_per_second (ObjectCacheGetDurationMs 0x11CE20: the
    motion lasts frame_count * 1000 / frames_per_second ms); between two frames the rotation goes by
    QuaternionSlerp and the translation by a straight line (TransformTrackSample 0x11F680). A key is the
    node's transform against its parent (MotionFileBuildBoneMatrices 0x11CED0: QuaternionToMatrix of the
    key, times the parent's matrix).

vcObject (0x07, version 9; vcObject_Load 0x13B8B0) -- an object placed in a scene.

    f32 position[3]; f32 rotation[9] (three rows); u32 word_1E0; u32 flags (vcSceneObject +0x90);
    object reference model (a vcMesh); u32 child_count; child_count x object reference (in the game's
    files the mesh's vcMaterials)

vcMultiSubObject (0x0C, version 8; vcMultiSubObject_Load 0x121B40) -- a vcMultiSub placed in a level.

    f32 position[3]; f32 rotation[9]; u32 word_C0; object reference main_object (the vcMultiSub)

vcSceneExport (0x08, version 2; vcSceneExport_Load 0x133E80) -- a scene as the exporter wrote it.

    char header[0x104] (zeros in every file of the game); u32 object_count;
    object_count x        object reference (a vcObject, seven times a vcLight); u32 word_04 (-1 or 0)

vcTerrain (0x0E, version 9; vcTerrain_Load 0x1258D0) -- a level's ground: a grid of heights, the textures
of its tiles and the things that stand on it.

    u32 word_BC (0); u32 grid_width, grid_height (the grid's corners: 129 or 257, a power of 2 and one);
    f32 word_264EC; u32 word_E0, word_264F0, word_264F4; f32 origin[3]
    u32 object_count; object_count x object reference (vcTexture: the tiles' textures)
    object reference base_object (a vcTexture)
    u8 heights[grid_width * grid_height]            a row after another       -> <name>.heights.png
    u8 texture_indices[grid_width * grid_height]                             -> <name>.texture_indices.png
    u32 word_25FE8[0x100]
    u16 tile_kinds[tiles_across * tiles_across]     tiles_across = grid_width / 4 (a tile: 4 x 4 cells)
    u8 height_ranges[2 * (1 + 4 + 16 + ... )]       two bytes a node, a level 4 times the one before,
                                                    from one node to one a tile: log2(tiles_across) + 1 levels
    u32 mesh_count, u32 word_26520, u32 cell_count
    mesh_count x object reference (vcRefObject: the lights, trees... that stand on the ground)
    u32 word_26528[tiles_across * tiles_across]
    cell_count x 0x10     f32 corner[3]; u32 word_0C

The texts: assets/models/<container>/<name>.model.txt and <name>.motion.txt, one per asset (a copy in
another file with the same text shares it), <name>.terrain.txt with its two greyscale images, a pixel a
corner of the grid; <container>.objects.txt, .instances.txt and .scenes.txt, one
per file of the game, a block per record with the offset it is at. Lines `# ...` are notes for the reader:
a model's nodes as a tree, with what each one draws.
"""
import collections, json, os, shutil, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc2

KIND = "models"


def float_tokens(raw):
    """The float32s of raw as texts that give the same bits back."""
    return [repr(v) if v == v else "0x%08X" % b
            for (v,), (b,) in zip(struct.iter_unpack("<f", raw), struct.iter_unpack("<I", raw))]


def float_bytes(tokens):
    return b"".join(struct.pack("<I", int(t, 16)) if t.startswith("0x") else struct.pack("<f", float(t))
                    for t in tokens)


def quote(text):
    return json.dumps(text)


def unquote(value):
    """(the text a value starts with, what follows it)."""
    text, end = json.JSONDecoder().raw_decode(value)
    return text, value[end:].strip()


class Reader:
    """A record's bytes into lines: ("key", "value"), ("[", "section") and ("#", "note")."""
    reading = True

    def __init__(self, d, p, table):
        self.d, self.p, self.table, self.lines, self.images = d, p, table, [], {}

    def put(self, key, value):
        self.lines.append((key, value))

    def section(self, text):
        self.lines.append(("[", text))

    def note(self, text):
        self.lines.append(("#", text))

    def take(self, n):
        self.p += n
        if self.p > len(self.d):
            raise ValueError("past the end of the file")
        return self.d[self.p - n:self.p]

    def u32(self, key):
        v = struct.unpack("<I", self.take(4))[0]
        self.put(key, str(v))
        return v

    def s32(self, key):
        v = struct.unpack("<i", self.take(4))[0]
        self.put(key, str(v))
        return v

    def hex32(self, key):
        v = struct.unpack("<I", self.take(4))[0]
        self.put(key, "0x%X" % v)
        return v

    def floats(self, key, n):
        self.put(key, " ".join(float_tokens(self.take(4 * n))))

    def blob(self, key, n):
        self.put(key, self.take(n).hex())

    def rows(self, key, code, count, per_row):
        """count numbers (struct's `code` each) as lines of per_row: key_0, key_1..."""
        values = struct.unpack("<%d%s" % (count, code), self.take(count * struct.calcsize(code)))
        for row in range(0, count, per_row):
            self.put("%s_%d" % (key, row // per_row), " ".join(str(v) for v in values[row:row + per_row]))

    def image(self, key, width, height):
        """width x height bytes that go out as a greyscale image, not as text."""
        self.images[key] = (width, height, self.take(width * height))
        self.put(key, "%d x %d, the image .%s.png" % (width, height, key))

    def name(self, key, size):
        """A text in a field of `size` bytes: what follows its 0, when it is not zeros, as `tail <hex>`."""
        raw = self.take(size)
        text, _, tail = raw.partition(b"\0")
        if b"\0" not in raw or not all(32 <= c < 127 for c in text):
            self.put(key, "hex " + raw.hex())
            return raw.hex()
        text = text.decode("ascii")
        tail = tail.rstrip(b"\0")
        self.put(key, quote(text) + (" tail " + tail.hex() if tail else ""))
        return text

    def obj(self, key):
        """An object reference; a new object's record is stepped over."""
        if struct.unpack("<I", self.take(4))[0] == 0:
            value = "none"
        else:
            index = struct.unpack("<i", self.take(4))[0]
            if index >= 0:
                if index >= len(self.table.made) or self.table.made[index].at >= self.p:
                    raise ValueError("reference to object %d, not made yet" % index)
                r = self.table.made[index]
                first = self.table.first[r.cls, r.name] == index
                value = "ref %s%s %s" % ("" if first else "#%d " % index, vc2.CLASSES[r.cls], quote(r.name))
            else:
                r = vc2.record_at(self.d, self.p - 8)
                if index != -1 or r is None:
                    raise ValueError("no object at 0x%X" % (self.p - 8))
                value = "new %s %s" % (vc2.CLASSES[r.cls], quote(r.name))
                self.p = r.end
        self.put(key, value)
        return value


class Writer:
    """A record's lines back into bytes. `d` and `at`: the game's file and where the record is in it, for
    the new objects inside, whose bytes are the game's."""
    reading = False

    def __init__(self, lines, d, at, table, images=None):
        self.lines = [l for l in lines if l[0] != "#"]
        self.n, self.d, self.at, self.table, self.out = 0, d, at, table, bytearray()
        self.images = images

    def next(self, key):
        if self.n >= len(self.lines):
            raise ValueError("the text ends before %s" % key)
        k, value = self.lines[self.n]
        self.n += 1
        if k != key:
            raise ValueError("%s where %s was expected" % (k, key))
        return value

    def section(self, text):
        self.next("[")

    def note(self, text):
        pass

    def u32(self, key):
        v = int(self.next(key), 0)
        self.out += struct.pack("<I", v)
        return v

    hex32 = u32

    def s32(self, key):
        v = int(self.next(key), 0)
        self.out += struct.pack("<i", v)
        return v

    def floats(self, key, n):
        tokens = self.next(key).split()
        if len(tokens) != n:
            raise ValueError("%s: %d numbers, not %d" % (key, len(tokens), n))
        self.out += float_bytes(tokens)

    def blob(self, key, n):
        self.out += bytes.fromhex(self.next(key))

    def rows(self, key, code, count, per_row):
        values = []
        for row in range(0, count, per_row):
            values += [int(v) for v in self.next("%s_%d" % (key, row // per_row)).split()]
        self.out += struct.pack("<%d%s" % (count, code), *values)

    def image(self, key, width, height):
        self.next(key)
        w, h, pixels = self.images(key)
        if (w, h) != (width, height):
            raise ValueError("%s: an image of %d x %d, not %d x %d" % (key, w, h, width, height))
        self.out += pixels

    def name(self, key, size):
        value = self.next(key)
        if value.startswith("hex "):
            self.out += bytes.fromhex(value[4:])
            return value[4:]
        text, rest = unquote(value)
        raw = text.encode("ascii") + b"\0" + (bytes.fromhex(rest[5:]) if rest.startswith("tail ") else b"")
        self.out += raw.ljust(size, b"\0")
        return text

    def obj(self, key):
        value = self.next(key)
        if value == "none":
            self.out += struct.pack("<I", 0)
            return value
        how, rest = value.split(" ", 1)
        number = None
        if rest.startswith("#"):
            number, rest = rest[1:].split(" ", 1)
        cls, rest = rest.split(" ", 1)
        name = unquote(rest)[0]
        if how == "ref":
            index = int(number) if number is not None else self.table.first[vc2.CLASS_NUMBER[cls], name]
            self.out += struct.pack("<Ii", 1, index)
        else:
            p = self.at + len(self.out)
            r = vc2.record_at(self.d, p)
            if r is None or vc2.CLASSES[r.cls] != cls or r.name != name:
                raise ValueError("the game's file has no %s %s at 0x%X" % (cls, quote(name), p))
            self.out += self.d[p:r.end]
        return value


# What each class's Load reads, once for both ways: `io` is a Reader or a Writer.

def matrix4(io):
    for row in range(4):
        io.floats("matrix_row_%d" % row, 4)


def placed_box(io):
    """A named box on a node: a record of a vcMultiSub's two tables after its objects."""
    name = io.name("name", 0x20)
    io.u32("node")
    io.u32("word_24")
    io.floats("box_min", 3)
    io.floats("box_max", 3)
    matrix4(io)
    return name


def multi_sub(io, version):
    if version != 1:
        raise ValueError("version %d" % version)
    node_count = io.u32("node_count")
    object_count = io.u32("object_count")
    point_count = io.u32("point_count")
    box_count = io.u32("box_count")
    if point_count > 0x30 or box_count > 0x30:
        raise ValueError("more than 0x30 records in a table: the game clamps the count")
    mark = len(io.lines) if io.reading else 0
    nodes, draws = [], collections.defaultdict(list)
    for i in range(node_count):
        io.section("node %d" % i)
        name = io.name("name", 0x3C)
        parent = io.s32("parent")
        matrix4(io)
        nodes.append((name, parent))
    for i in range(object_count):
        io.section("object %d" % i)
        what = io.obj("object")
        draws[io.u32("node")].append(what)
        for j in range(io.u32("material_count")):
            io.obj("material_%d" % j)
    for i in range(point_count):
        io.section("point %d" % i)
        placed_box(io)
    for i in range(box_count):
        io.section("box %d" % i)
        placed_box(io)
    if io.reading:
        io.lines[mark:mark] = [("#", t) for t in node_tree(nodes, draws)]


def node_tree(nodes, draws):
    """The nodes as a tree, a line each: number, name and the objects it draws."""
    children = collections.defaultdict(list)
    for i, (name, parent) in enumerate(nodes):
        children[parent if 0 <= parent < len(nodes) and parent != i else -1].append(i)
    out, seen = ["the nodes, each under its parent, with what it draws:"], set()

    def walk(i, depth):
        if i in seen:
            return
        seen.add(i)
        what = "".join("   <- " + w.split(" ", 1)[1] for w in draws.get(i, []))
        out.append("%s%d %s%s" % ("  " * (depth + 1), i, nodes[i][0], what))
        for c in children[i]:
            walk(c, depth + 1)
    for root in children[-1]:
        walk(root, 0)
    for i in range(len(nodes)):
        walk(i, 0)
    return out


def motion_files(io, version):
    """The keys go to the text by track, and to the file by frame."""
    if version != 7:
        raise ValueError("version %d" % version)
    frame_count = io.u32("frame_count")
    track_count = io.u32("track_count")
    io.floats("frames_per_second", 1)
    io.u32("word_04")
    animated_count = io.u32("animated_count")
    key_count = io.u32("key_count")
    if key_count != track_count + (frame_count - 1) * animated_count:
        raise ValueError("key_count is not track_count + (frame_count - 1) * animated_count")
    if io.reading:
        fps = struct.unpack_from("<f", io.d, io.p - 16)[0]
        slots = struct.unpack("<%di" % track_count, io.take(4 * track_count))
        if [s for s in slots if s != -1] != list(range(animated_count)):
            raise ValueError("the animated tracks are not numbered in their order")
        keys = io.take(0x20 * key_count)
        io.note("key <frame> = time <seconds>  rotation <x y z w>  translation <x y z>")

        def key(frame, k):
            f = float_tokens(keys[0x20 * k:0x20 * k + 0x1C])
            if keys[0x20 * k + 0x1C:0x20 * k + 0x20] != b"\0\0\0\0":
                raise ValueError("a key's last word is not 0")
            io.put("key %d" % frame, "time %s  rotation %s  translation %s" % (
                repr(frame / fps) if fps else "0", " ".join(f[:4]), " ".join(f[4:])))
        for t, slot in enumerate(slots):
            io.section("track %d %s" % (t, "still" if slot == -1 else "animated"))
            key(0, t)
            if slot != -1:
                for frame in range(1, frame_count):
                    key(frame, track_count + (frame - 1) * animated_count + slot)
    else:
        slots, keys, slot = [], [b""] * key_count, 0
        for t in range(track_count):
            animated = io.next("[").split()[2] == "animated"
            slots.append(slot if animated else -1)
            for frame in range(frame_count if animated else 1):
                v = io.next("key %d" % frame).split()
                if v[0] != "time" or v[2] != "rotation" or v[7] != "translation" or len(v) != 11:
                    raise ValueError("track %d key %d: not a key" % (t, frame))
                k = t if frame == 0 else track_count + (frame - 1) * animated_count + slot
                keys[k] = float_bytes(v[3:7] + v[8:11]) + b"\0\0\0\0"
            slot += animated
        if slot != animated_count:
            raise ValueError("%d animated tracks, animated_count says %d" % (slot, animated_count))
        io.out += struct.pack("<%di" % track_count, *slots) + b"".join(keys)


def placement(io):
    io.floats("position", 3)
    for row in range(3):
        io.floats("rotation_row_%d" % row, 3)


def scene_object(io, version):
    if version != 9:
        raise ValueError("version %d" % version)
    placement(io)
    io.hex32("word_1E0")
    io.hex32("flags")
    io.obj("model")
    for i in range(io.u32("child_count")):
        io.obj("child_%d" % i)


def multi_sub_object(io, version):
    if version != 8:
        raise ValueError("version %d" % version)
    placement(io)
    io.hex32("word_C0")
    io.obj("main_object")


def scene_export(io, version):
    if version != 2:
        raise ValueError("version %d" % version)
    io.name("header", 0x104)
    for i in range(io.u32("object_count")):
        io.section("entry %d" % i)
        io.obj("object")
        io.hex32("word_04")


def terrain(io, version):
    if version != 9:
        raise ValueError("version %d" % version)
    io.u32("word_BC")
    width = io.u32("grid_width")
    height = io.u32("grid_height")
    tiles = width // 4
    if tiles < 1 or tiles & (tiles - 1):
        raise ValueError("a grid %d wide" % width)
    io.floats("word_264EC", 1)
    io.hex32("word_E0")
    io.hex32("word_264F0")
    io.hex32("word_264F4")
    io.floats("origin", 3)
    for i in range(io.u32("object_count")):
        io.obj("object_%d" % i)
    io.obj("base_object")
    io.image("heights", width, height)
    io.image("texture_indices", width, height)
    io.section("word_25FE8")
    io.rows("word_25FE8", "I", 0x100, 16)
    io.section("tile_kinds")
    io.rows("tile_kinds", "H", tiles * tiles, tiles)
    io.section("height_ranges")
    for level in range(tiles.bit_length()):
        for row in range(1 << level):
            io.blob("level_%d_row_%d" % (level, row), 2 << level)
    io.section("meshes")
    mesh_count = io.u32("mesh_count")
    io.u32("word_26520")
    cell_count = io.u32("cell_count")
    for i in range(mesh_count):
        io.obj("mesh_%d" % i)
    io.section("word_26528")
    io.rows("word_26528", "I", tiles * tiles, tiles)
    io.section("cells")
    io.note("cell <number> = corner <x y z>  word_0C")
    for i in range(cell_count):
        if io.reading:
            raw = io.take(16)
            io.put("cell %d" % i, "%s  %d" % (" ".join(float_tokens(raw[:12])), struct.unpack_from("<I", raw, 12)[0]))
        else:
            v = io.next("cell %d" % i).split()
            io.out += float_bytes(v[:3]) + struct.pack("<I", int(v[3]))


# class: (what reads it, the text's extension, whether copies in several files share a text)
LAYOUTS = {0x0A: (multi_sub, ".model.txt", True),
           0x09: (motion_files, ".motion.txt", True),
           0x07: (scene_object, ".objects.txt", False),
           0x0C: (multi_sub_object, ".instances.txt", False),
           0x08: (scene_export, ".scenes.txt", False),
           0x0E: (terrain, ".terrain.txt", True)}


class Table:
    """The objects a file makes, in its order: what a reference's index counts."""

    def __init__(self, d):
        self.made, self.first = list(vc2.records(d)), {}
        for i, r in enumerate(self.made):
            self.first.setdefault((r.cls, r.name), i)


def read_record(d, r, table):
    """A record's lines, header first, and its images; an error when its Load would not stop at its
    end."""
    io = Reader(d, r.payload, table)
    LAYOUTS[r.cls][0](io, r.version)
    if io.p != r.end:
        raise ValueError("read to 0x%X, the record ends at 0x%X" % (io.p, r.end))
    return [("[", "%s %s" % (vc2.CLASSES[r.cls], quote(r.name))), ("guid", r.words.hex()),
            ("record_flags", "0x%X" % r.flags), ("version", str(r.version))] + io.lines, io.images


def build_record(lines, d, at, stamp, table, images=None):
    """The record's bytes from its lines (and the game's bytes for the new objects inside it)."""
    cls, rest = lines[0][1].split(" ", 1)
    name = unquote(rest)[0]
    fields = dict(lines[1:4])
    flags, version = int(fields["record_flags"], 0), int(fields["version"])
    head = struct.pack("<IiIIH", 1, -1, vc2.CLASS_NUMBER[cls], flags, len(name) + 1)
    head += name.encode("ascii") + b"\0" + bytes.fromhex(fields["guid"])
    head += b"\0" * (-(at + len(head)) % 4)
    io = Writer(lines[4:], d, at + len(head) + 12, table, images)
    LAYOUTS[vc2.CLASS_NUMBER[cls]][0](io, version)
    if io.n != len(io.lines):
        raise ValueError("lines left over: %s" % io.lines[io.n][0])
    return head + struct.pack("<III", stamp, version, at + len(head) + 12 + len(io.out)) + bytes(io.out)


def to_text(lines):
    out = []
    for key, value in lines:
        if key == "[":
            if out:
                out.append("")
            out.append("[%s]" % value)
        elif key == "#":
            out.append("# " + value)
        else:
            out.append("%s = %s" % (key, value))
    return "\n".join(out) + "\n"


def from_text(text):
    """A text's blocks, one per record: the record's lines, and under "at", "stamp" and "stamps" what
    the text says of where it is."""
    blocks, lines = [], None
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line[1:-1]
            if section.split(" ", 1)[0] in vc2.CLASS_NUMBER:
                lines = [("[", section)]
                blocks.append({"lines": lines, "stamps": {}})
                where = lines
            elif section == "stamps":
                where = None
            else:
                where = lines
                lines.append(("[", section))
            continue
        key, _, value = line.partition(" = ")
        if where is None:
            container, at = key.split()
            blocks[-1]["stamps"][container, int(at, 16)] = int(value, 16)
        elif key in ("at", "stamp") and len(lines) == 1:
            blocks[-1][key] = int(value, 16)
        else:
            lines.append((key, value))
    return blocks


def image_of(rel, key):
    """The image `key` of the record whose text is rel: beside it, with its name."""
    return rel.rsplit(".", 2)[0] + ".%s.png" % key


def write_image(path, width, height, pixels):
    """An 8-bit greyscale PNG, a byte a pixel."""
    def part(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    lines = b"".join(b"\0" + pixels[y * width:(y + 1) * width] for y in range(height))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) +
                part(b"IDAT", zlib.compress(lines, 9)) + part(b"IEND", b""))


def read_image(path):
    """(width, height, pixels) of an 8-bit greyscale PNG, whatever program saved it."""
    d = open(path, "rb").read()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("%s is not a PNG" % path)
    p, data = 8, b""
    while p < len(d):
        n, tag = struct.unpack_from(">I4s", d, p)
        if tag == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack_from(">IIBBBBB", d, p + 8)
            if (depth, colour, interlace) != (8, 0, 0):
                raise ValueError("%s is not an 8-bit greyscale image" % path)
        elif tag == b"IDAT":
            data += d[p + 8:p + 8 + n]
        p += 12 + n
    data = zlib.decompress(data)
    out, before = bytearray(), bytes(width)
    for y in range(height):
        kind, line = data[y * (width + 1)], bytearray(data[y * (width + 1) + 1:(y + 1) * (width + 1)])
        for x in range(width if kind else 0):          # the line's filter undone
            a, b, c = line[x - 1] if x else 0, before[x], before[x - 1] if x else 0
            if kind == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                guess = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else:
                guess = (0, a, b, (a + b) // 2)[kind]
            line[x] = (line[x] + guess) & 0xFF
        out += line
        before = line
    return width, height, bytes(out)


def folder_of(container, containers):
    """The folder a file's texts go to: its name, with its class when two files have the same name."""
    name = container.split("/")[-1]
    same = [c for c in containers if c.split("/")[-1] == name]
    return name if len(same) == 1 else container.replace("/", "_")


def extract():
    index = vc2.Index(KIND)
    shutil.rmtree(index.root, ignore_errors=True)
    files = vc2.game_files()
    containers = [c for c, _ in files]
    found, parsed, failures, stamps = collections.Counter(), collections.Counter(), [], collections.defaultdict(list)
    texts = collections.Counter()
    for container, path in files:
        d = open(path, "rb").read()
        table = Table(d)
        folder = folder_of(container, containers)
        own = collections.defaultdict(list)
        for r in table.made:
            if r.cls not in LAYOUTS:
                continue
            found[r.cls] += 1
            try:
                lines, images = read_record(d, r, table)
            except (ValueError, struct.error) as e:
                failures.append("%s 0x%X %s %s: %s" % (container, r.at, vc2.CLASSES[r.cls], quote(r.name), e))
                continue
            parsed[r.cls] += 1
            ext, shared = LAYOUTS[r.cls][1:]
            if shared:
                text = to_text(lines)
                raw = text.encode("ascii") + b"".join(pixels for _, _, pixels in images.values())
                rel, new = index.place(container, r, raw, ext, folder)
                if new:
                    texts[r.cls] += 1
                    for key, (width, height, pixels) in images.items():
                        write_image(index.path(image_of(rel, key)), width, height, pixels)
                    with open(index.path(rel), "w", encoding="ascii", newline="\n") as f:
                        f.write(text)
                stamps[rel].append("%s 0x%X = 0x%08X" % (container, r.at, r.stamp))
            else:
                lines[1:1] = [("at", "0x%X" % r.at), ("stamp", "0x%08X" % r.stamp)]
                own[r.cls].append(to_text(lines))
                index.lines.append((container, r.at, r.name, "%s/%s%s" % (folder, folder, ext)))
        for cls, blocks in own.items():
            texts[cls] += 1
            with open(index.path("%s/%s%s" % (folder, folder, LAYOUTS[cls][1])), "w", encoding="ascii",
                      newline="\n") as f:
                f.write("\n".join(blocks))
    for rel, lines in stamps.items():
        with open(index.path(rel), "a", encoding="ascii", newline="\n") as f:
            f.write("\n[stamps]\n" + "\n".join(lines) + "\n")
    index.save()
    for cls in LAYOUTS:
        print("%-18s %5d records, %5d read to their end, %5d texts" % (
            vc2.CLASSES[cls], found[cls], parsed[cls], texts[cls]))
    for line in failures:
        print("NOT READ " + line)
    return not failures


def check():
    """Every record of the index rebuilt from its text and compared with the game's bytes."""
    paths = dict(vc2.game_files())
    by_container = collections.defaultdict(list)
    for line in vc2.Index.load(KIND):
        by_container[line[0]].append(line)
    root = os.path.join(vc2.ASSETS, KIND)
    total, same, failures = collections.Counter(), collections.Counter(), []
    for container, lines in by_container.items():
        d = open(paths[container], "rb").read()
        table = Table(d)
        per_file = {}
        for _, at, name, rel in lines:
            r, images = vc2.record_at(d, at), None
            total[r.cls] += 1
            try:
                if LAYOUTS[r.cls][2]:
                    block = from_text(open(os.path.join(root, rel), encoding="ascii").read())[0]
                    stamp = block["stamps"][container, at]
                    images = lambda key, rel=rel: read_image(os.path.join(root, image_of(rel, key)))
                else:
                    if rel not in per_file:
                        per_file = {rel: {b["at"]: b for b in from_text(
                            open(os.path.join(root, rel), encoding="ascii").read())}}
                    block = per_file[rel][at]
                    stamp = block["stamp"]
                built = build_record(block["lines"], d, at, stamp, table, images)
            except (ValueError, KeyError, IndexError, struct.error) as e:
                failures.append("%s  %s 0x%X %s: %s" % (rel, container, at, quote(name), e))
                continue
            game = d[at:r.end]
            if built == game:
                same[r.cls] += 1
            else:
                first = next((i for i, (a, b) in enumerate(zip(built, game)) if a != b), min(len(built), len(game)))
                failures.append("%s  %s 0x%X %s: differs at +0x%X (%d bytes built, %d in the game)" % (
                    rel, container, at, quote(name), first, len(built), len(game)))
    for cls in LAYOUTS:
        print("%-18s %5d records, %5d rebuilt identical" % (vc2.CLASSES[cls], total[cls], same[cls]))
    for line in failures:
        print("DIFFERENT " + line)
    return not failures


if __name__ == "__main__":
    sys.exit(0 if (check() if "--check" in sys.argv[1:] else extract()) else 1)
