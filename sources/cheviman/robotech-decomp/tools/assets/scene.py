"""The engine's small classes as text: materials, lights, splines, particle systems, skies, water, sounds.

    py -3.14 tools/assets/scene.py            the game's records to assets/scene/<container>/<class>.txt
    py -3.14 tools/assets/scene.py --check    the game's bytes rebuilt from those texts and compared

A text file holds one class's records of one container, in the file's order, each a block:

    [name]
    at = 0x1A2B                      where its header starts in the container
    header = flags=0x0 words=<16 bytes> stamp=0x... version=10
    field = value ...                what its Load reads, in the order it reads it

A float is written with the fewest digits that give its 32 bits back and always has a '.', an 'e', "inf"
or "nan"; a word in hex has 0x; anything else is a decimal integer. A field nothing in symbols.txt names is
word_<offset in the engine's record>, written as what its bits look like. A value is read back by how it
is written, so every word comes back as its 32 bits whatever the reader took it for.

An object reference (vcObjectLoad, 0x110E90) is one of

    none                             u32 0
    #12 vcTexture "name"             u32 1, s32 12: the 12th object the file has made (its records, counted
                                     from 0 in the file's order: every header, the nested ones too)
    new vcTexture "name"             u32 1, s32 -1, the object's whole record here in the file

The numbering holds on every reference by number of these classes (3,455): each names a record made
before it, of the class its field takes (a material's texture a vcTexture, a spline object's spline a
vcSpline, a sound's a vcSnd...). The extraction prints that table.

A record that follows inline is not part of the block: when it is of a class read here it has a block of
its own (in its class's file, at its own `at`), otherwise its extractor owns it. --check takes those bytes
from the game's file at the place they fall, so what is compared is the record's own bytes.

The layouts, each as its Load reads it and as every record of the game parses, to its header's `end`
exactly (f: float, u: u32, s: s32, x: flags, obj: an object reference; +N: where it goes in the record):

vcMaterial 0x02, version 10 (vcMaterial_Load 0x140150; struct vcMaterial, 0xB0 bytes)
    f[3] diffuse +00, f[3] word_0C, f[3] word_18, f[3] emissive +24   (before version 9 the load copies
                        diffuse over word_0C, and it is diffuse in all but 13 records; word_18 is 0 or
                        0.045 in most and in the rest what was in the exporter's memory)
    f alpha +30         under 1.0 with flags bit 0 the load sets word_3C to 1
    x flags +34         0x40: the colour goes in the texture factor; 1, 2, 0x80 pick render states
    u white +38         bit 0: the colour is not used (from version 8)
    u word_40 (50 in most), u word_44, word_48 (integers and floats both: not one thing), f word_4C
    obj textures[4] +50 the four stages' textures: a vcTexture or none; the game's files use only the
                        first two
    u word_3C           (from version 2)
    x texture_flags[4] +60   a word per stage: 0x80000000, 0x04000000 (scale), 0x02000000 (scroll)
    f[3] word_70[4]     a triple per stage, +70 +7C +88 +94 (from version 7): what the texture's
                        coordinates are scaled or scrolled by
    u texture_stages[4] +A0  (from version 9; the load then writes 0, 1, 2, 3 over their low halves)

vcLight 0x03, version 3 (vcLight_Load 0x129130; 0x40 bytes)
    f[3] word_00, f[3] word_0C (the place its quadtree entry is moved to), f word_18 (its reach: the load
    makes it 500000.0 when flags is 8), u word_1C, u word_20, x flags +24, u word_28, u word_2C

vcSpline 0x04, version 1 (vcSpline_Load 0x12F4E0, SplineLoadNodes 0x12F3B0)
    s node_count +00, u word_04, u word_08, u word_0C, f[3] word_10, f[3] word_1C (its box, BoxTransform)
    node_count nodes of 0x2C bytes: f[3], f[3], f[3], u, u

vcSplineObject 0x05, version 2 (vcSplineObject_Load 0x12F210; a vcSceneObject)
    f[3] position +24, f[9] rotation +00, f[4] word_C0, u word_D0, obj spline +BC, x flags +90

vcParticleSystem 0x0B, version 7 (vcParticleSystem_Load 0x1337A0; a vcSceneObject)
    f[3] word_BC, obj object +C8 (what its particles are drawn with: a vcMaterial), s particle_capacity
    (what EffectObjectSetElementCount is handed), word_EC, word_F0, f[3] word_F4, word_100, word_104,
    word_108, word_10C, word_110, word_114, word_118, word_120, word_124, word_12C, word_130, word_134,
    x word_138[8] (colours as 0xAARRGGBB words), word_158, word_15C, word_168, word_16C, word_11C (from
    version 4), word_174 (5), word_160 (6), word_164 (7)

vcRefObject 0x10, version 1 (vcRefObject_Load 0x1364B0)
    u word_000, s entry_count +004, obj model +008, entry_count obj entries

vcSkybox 0x11, version 1 (vcSkybox_Load 0x136A70)
    u word_00, s object_count +04, object_count obj objects +08

vcWater 0x13, version 6 (vcWater_Load 0x122930; a vcSceneObject)
    obj referenced_object +BC, s columns +E0, s rows +E4, f width +E8, f depth +EC, word_F0, word_F4,
    obj second_object +F8, u second_object_value +11C

vcSpaceScene 0x15, version 2 (vcSpaceScene_Load 0x134FD0)
    x clear_colour +04, obj material +00

vcLineEffect 0x16, version 0 (vcLineEffect_Load 0x13F380)
    obj linked_object +3C, word_00, word_04, word_08, word_0C, f spread +10, s point_count +14, word_18[3]

vcSkyScene 0x17, version 2 (vcSkyScene_Load 0x13F040)
    obj object +00, scale +04, f follow +08, x flags +0C

vcLensFlare 0x18, version 1 (vcLensFlare_Load 0x126760)
    word_00[3], obj pictures[5] +0C, word_14C

vcVolumeObject 0x1A, version 1 (vcVolumeObject_Load 0x127CD0; a vcSceneObject)
    f[3] position +24, f[9] rotation +00, f[3] hit_bounds_min +78, f[3] hit_bounds_max +84

vcSound 0x1D, version 0 (vcSound_Load 0x10F530)
    obj snd +00, x flags +04; with flags bit 0: f[3] position +18, f min_range +30, f max_range +34,
    f range_scale +38

Only the versions the game's files hold are read; another one is refused.
"""
import collections, math, os, struct, sys

import vc2

ROOT = os.path.join(vc2.ASSETS, "scene")
NEW = b"\x01\0\0\0\xff\xff\xff\xff"                 # an object reference's start when its record follows


# ---- a value as text and back -------------------------------------------------------------------------

def float_text(bits):
    """The shortest decimal that gives these 32 bits back; None when no decimal does (a NaN's payload)."""
    value = struct.unpack("<f", struct.pack("<I", bits))[0]
    if math.isnan(value) or math.isinf(value):
        text = repr(value)
    else:
        for digits in range(1, 10):
            text = "%.*g" % (digits, value)
            if struct.pack("<f", float(text)) == struct.pack("<I", bits):
                break
        text = repr(float(text))                    # 2.5e+02 as 250.0
    return text if value_bits(text) == bits else None


def value_text(bits, kind):
    """A word as its field's kind says: f float, s signed, x hex, u unsigned, w by what it looks like."""
    if kind == "w":
        value = abs(struct.unpack("<f", struct.pack("<I", bits))[0])
        kind = "u" if bits < 0x10000 else "s" if bits >= 0xFFFF0000 else \
            "f" if 1e-6 <= value <= 1e10 else "x"
    if kind == "f":
        return float_text(bits) or "0x%08X" % bits
    if kind == "s":
        return str(bits - (bits >> 31 << 32))
    return "0x%X" % bits if kind == "x" else str(bits)


def value_bits(text):
    """The 32 bits a written value stands for."""
    if text[:2].lower() == "0x":
        return int(text, 16)
    if any(c in text for c in ".einf") or text[-3:] == "nan":
        return struct.unpack("<I", struct.pack("<f", float(text)))[0]
    return int(text) & 0xFFFFFFFF


# ---- a record's payload, read from the file or written from its fields ---------------------------------

class Reader:
    """Takes a record's payload from the file: every field its class's layout asks for becomes a
    (name, text) of `fields`; the records that follow inline are stepped over and kept in `inline`."""

    def __init__(self, d, record, objects):
        self.d, self.p, self.record, self.objects = d, record.payload, record, objects
        self.fields, self.inline, self.references = [], [], []

    def v(self, name, kinds):
        words = struct.unpack_from("<%dI" % len(kinds), self.d, self.p)
        self.p += 4 * len(kinds)
        self.fields.append((name, " ".join(value_text(w, k) for w, k in zip(words, kinds))))
        return words[0] if len(kinds) == 1 else words

    def obj(self, name):
        present, = struct.unpack_from("<I", self.d, self.p)
        if present == 0:
            self.p += 4
            self.fields.append((name, "none"))
            return
        if present != 1:
            raise ValueError("%s: an object reference starts with 0x%X" % (name, present))
        index, = struct.unpack_from("<i", self.d, self.p + 4)
        if index >= 0:
            self.p += 8
            # The objects the file has made so far: the records whose header starts before here.
            target = self.objects[index] if index < len(self.objects) and \
                self.objects[index].at < self.p else None
            self.references.append((name, index, target))
            self.fields.append((name, '#%d %s "%s"' % (index, vc2.CLASSES[target.cls], target.name)
                                if target else "#%d ?" % index))
            return
        nested = vc2.record_at(self.d, self.p, self.record.end)
        if nested is None:
            raise ValueError("%s: no record at 0x%X" % (name, self.p))
        self.inline.append((name, nested))
        self.fields.append((name, 'new %s "%s"' % (vc2.CLASSES[nested.cls], nested.name)))
        self.p = nested.end


class Writer:
    """Makes a record's payload from its fields, by the same layout. `at` is where the payload starts in
    the game's file `d`: a record that follows inline is copied from there."""

    def __init__(self, fields, d, at):
        self.fields, self.d, self.at, self.out = fields, d, at, bytearray()

    def v(self, name, kinds):
        words = [value_bits(t) for t in self.fields[name].split()]
        if len(words) != len(kinds):
            raise ValueError("%s: %d values for %d" % (name, len(words), len(kinds)))
        self.out += struct.pack("<%dI" % len(words), *words)
        return words[0] if len(kinds) == 1 else words

    def obj(self, name):
        text = self.fields[name]
        if text == "none":
            self.out += struct.pack("<I", 0)
        elif text[0] == "#":
            self.out += struct.pack("<Ii", 1, int(text[1:].split()[0]))
        else:
            cls, title = text[4:].split(" ", 1)
            p = self.at + len(self.out)
            nested = vc2.record_at(self.d, p)
            if nested is None or vc2.CLASSES[nested.cls] != cls or '"%s"' % nested.name != title:
                raise ValueError("%s: the game's file has no %s at 0x%X" % (name, text[4:], p))
            self.out += self.d[nested.at:nested.end]


# ---- the classes' layouts: one description for both directions -----------------------------------------

def material(s, version):
    s.v("diffuse", "fff")
    s.v("word_0C", "fff")
    s.v("word_18", "fff")
    s.v("emissive", "fff")
    s.v("alpha", "f")
    s.v("flags", "x")
    s.v("white", "u")
    s.v("word_40", "u")
    s.v("word_44", "u")
    s.v("word_48", "w")
    s.v("word_4C", "f")
    for i in range(4):
        s.obj("texture_%d" % i)
    s.v("word_3C", "u")
    s.v("texture_flags", "xxxx")
    for i in range(4):
        s.v("word_%02X" % (0x70 + 12 * i), "fff")
    s.v("texture_stages", "uuuu")


def light(s, version):
    s.v("word_00", "fff")
    s.v("word_0C", "fff")
    s.v("word_18", "f")
    s.v("word_1C", "f")
    s.v("word_20", "u")
    s.v("flags", "x")
    s.v("word_28", "u")
    s.v("word_2C", "u")


def spline(s, version):
    count = s.v("node_count", "s")
    for name in ("word_04", "word_08", "word_0C"):
        s.v(name, "u")
    s.v("word_10", "fff")
    s.v("word_1C", "fff")
    for i in range(count):
        s.v("node_%d" % i, "fffffffffuu")


def spline_object(s, version):
    s.v("position", "fff")
    s.v("rotation", "f" * 9)
    s.v("word_C0", "ffff")
    s.v("word_D0", "u")
    s.obj("spline")
    s.v("flags", "x")


def particle_system(s, version):
    s.v("word_BC", "fff")
    s.obj("object")
    s.v("particle_capacity", "s")
    s.v("word_EC", "x")
    s.v("word_F0", "f")
    s.v("word_F4", "fff")
    for offset, kind in ((0x100, "u"), (0x104, "f"), (0x108, "f"), (0x10C, "f"), (0x110, "u"), (0x114, "u"),
                         (0x118, "u"), (0x120, "f"), (0x124, "f"), (0x12C, "f"), (0x130, "u"), (0x134, "u")):
        s.v("word_%03X" % offset, kind)
    s.v("word_138", "x" * 8)
    for offset, kind in ((0x158, "u"), (0x15C, "u"), (0x168, "f"), (0x16C, "f"), (0x11C, "u"), (0x174, "u"),
                         (0x160, "s"), (0x164, "u")):
        s.v("word_%03X" % offset, kind)


def ref_object(s, version):
    s.v("word_000", "u")
    count = s.v("entry_count", "s")
    s.obj("model")
    for i in range(count):
        s.obj("entry_%d" % i)


def skybox(s, version):
    s.v("word_00", "u")
    count = s.v("object_count", "s")
    for i in range(count):
        s.obj("object_%d" % i)


def water(s, version):
    s.obj("referenced_object")
    s.v("columns", "s")
    s.v("rows", "s")
    s.v("width", "f")
    s.v("depth", "f")
    s.v("word_F0", "f")
    s.v("word_F4", "u")
    s.obj("second_object")
    s.v("second_object_value", "u")


def space_scene(s, version):
    s.v("clear_colour", "x")
    s.obj("material")


def line_effect(s, version):
    s.obj("linked_object")
    s.v("word_00", "u")
    for name in ("word_04", "word_08", "word_0C"):
        s.v(name, "f")
    s.v("spread", "f")
    s.v("point_count", "s")
    s.v("word_18", "fff")


def sky_scene(s, version):
    s.obj("object")
    s.v("scale", "s")
    s.v("follow", "f")
    s.v("flags", "x")


def lens_flare(s, version):
    s.v("word_00", "fff")
    for i in range(5):
        s.obj("picture_%d" % i)
    s.v("word_14C", "w")


def volume_object(s, version):
    s.v("position", "fff")
    s.v("rotation", "f" * 9)
    s.v("hit_bounds_min", "fff")
    s.v("hit_bounds_max", "fff")


def sound(s, version):
    s.obj("snd")
    if s.v("flags", "x") & 1:
        s.v("position", "fff")
        s.v("min_range", "f")
        s.v("max_range", "f")
        s.v("range_scale", "f")


# class number: (its text file, the version read, its layout)
LAYOUTS = {0x02: ("materials", 10, material), 0x03: ("lights", 3, light), 0x04: ("splines", 1, spline),
           0x05: ("spline_objects", 2, spline_object), 0x0B: ("particles", 7, particle_system),
           0x10: ("ref_objects", 1, ref_object), 0x11: ("skyboxes", 1, skybox), 0x13: ("water", 6, water),
           0x15: ("space_scenes", 2, space_scene), 0x16: ("line_effects", 0, line_effect),
           0x17: ("sky_scenes", 2, sky_scene), 0x18: ("lens_flares", 1, lens_flare),
           0x1A: ("volumes", 1, volume_object), 0x1D: ("sounds", 0, sound)}
BY_FILE = {entry[0]: number for number, entry in LAYOUTS.items()}


# ---- a record to its block and back --------------------------------------------------------------------

def read(d, record, objects):
    """A record's Reader, its payload followed by its class's layout. The layout must end where the
    header says the record does."""
    stem, version, layout = LAYOUTS[record.cls]
    if record.version != version:
        raise ValueError("version %d, not %d" % (record.version, version))
    reader = Reader(d, record, objects)
    layout(reader, version)
    if reader.p != record.end:
        raise ValueError("read to 0x%X, the record ends at 0x%X" % (reader.p, record.end))
    return reader


def block(d, record, reader):
    """The record as text. The header's own words go on one line: its flags, the 16 bytes after the name
    and the stamp are the file's, nothing in the layout gives them."""
    lines = ["[%s]" % record.name, "at = 0x%X" % record.at,
             "header = flags=0x%X words=%s stamp=0x%X version=%d" %
             (record.flags, record.words.hex(), record.stamp, record.version)]
    q = record.at + 18 + len(record.name) + 1 + 16
    if any(d[q:record.payload - 12]):
        raise ValueError("the bytes that put the header on a multiple of 4 are not 0")
    lines += ["%s = %s" % field for field in reader.fields]
    return "\n".join(lines) + "\n"


def blocks(path):
    """A text file's blocks as (name, {field: text}), in its order."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("["):
                out.append((line[1:-1], {}))
            elif line and not line.startswith("#"):
                key, text = line.split(" = ", 1)
                out[-1][1][key] = text
    return out


def rebuild(cls, name, fields, d):
    """The record's bytes from its block: the header, then the payload its layout writes; the records
    that follow inline come from the game's file `d`."""
    at = int(fields["at"], 16)
    head = dict(part.split("=") for part in fields["header"].split())
    raw = name.encode("ascii") + b"\0"
    out = NEW + struct.pack("<IIH", cls, int(head["flags"], 16), len(raw)) + raw + bytes.fromhex(head["words"])
    out += bytes(-(at + len(out)) & 3)
    version = int(head["version"])
    payload = at + len(out) + 12
    writer = Writer(fields, d, payload)
    LAYOUTS[cls][2](writer, version)
    return at, out + struct.pack("<III", int(head["stamp"], 16), version, payload + len(writer.out)) + \
        bytes(writer.out)


# ---- the two commands ----------------------------------------------------------------------------------

def extract():
    count, parsed, failures = collections.Counter(), collections.Counter(), []
    targets, unresolved = collections.Counter(), []
    for container, path in vc2.game_files():
        d = open(path, "rb").read()
        objects = list(vc2.records(d))
        texts = collections.defaultdict(list)
        for record in objects:
            if record.cls not in LAYOUTS:
                continue
            count[record.cls] += 1
            try:
                reader = read(d, record, objects)
                texts[record.cls].append(block(d, record, reader))
            except (ValueError, struct.error) as error:
                failures.append("%s 0x%X %s \"%s\": %s" % (container, record.at, vc2.CLASSES[record.cls],
                                                             record.name, error))
                continue
            parsed[record.cls] += 1
            for name, index, target in reader.references:
                field = name.rstrip("0123456789")
                if target is None:
                    unresolved.append("%s 0x%X %s: #%d" % (container, record.at, name, index))
                else:
                    targets[(vc2.CLASSES[record.cls], field, "#", vc2.CLASSES[target.cls])] += 1
            for name, nested in reader.inline:
                targets[(vc2.CLASSES[record.cls], name.rstrip("0123456789"), "new",
                         vc2.CLASSES[nested.cls])] += 1
        folder = os.path.join(ROOT, *container.split("/"))
        for cls, items in texts.items():
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, LAYOUTS[cls][0] + ".txt"), "w", encoding="utf-8",
                      newline="\n") as f:
                f.write("# %s: the %s records of %s, in the file's order\n\n" %
                        (LAYOUTS[cls][0], vc2.CLASSES[cls], container))
                f.write("\n".join(items))
    for cls in sorted(LAYOUTS):
        print("0x%02X %-18s %5d records, %5d read to their end" %
              (cls, vc2.CLASSES[cls], count[cls], parsed[cls]))
    print("\nwhat the object references hold (# the file's object of that number, new: a record inline):")
    for key in sorted(targets):
        print("  %-18s %-20s %-3s %-18s %5d" % (key + (targets[key],)))
    print("%d references by number name no object made before them" % len(unresolved))
    for line in unresolved[:20] + failures[:40]:
        print("  " + line)
    return not failures


def check():
    same, differ, failures = collections.Counter(), collections.Counter(), []
    for container, path in vc2.game_files():
        folder = os.path.join(ROOT, *container.split("/"))
        if not os.path.isdir(folder):
            continue
        d = open(path, "rb").read()
        for file in sorted(os.listdir(folder)):
            cls = BY_FILE[file[:-4]]
            for name, fields in blocks(os.path.join(folder, file)):
                try:
                    at, raw = rebuild(cls, name, fields, d)
                    ok = raw == d[at:at + len(raw)] and vc2.record_at(d, at).end == at + len(raw)
                    why = "the bytes differ"
                except (ValueError, KeyError, struct.error) as error:
                    ok, why = False, str(error)
                if ok:
                    same[cls] += 1
                else:
                    differ[cls] += 1
                    failures.append("%s %s [%s]: %s" % (container, file, name, why))
    for cls in sorted(LAYOUTS):
        print("0x%02X %-18s %5d identical, %5d not" % (cls, vc2.CLASSES[cls], same[cls], differ[cls]))
    for line in failures[:40]:
        print("  " + line)
    return not failures


if __name__ == "__main__":
    sys.exit(0 if (check() if "--check" in sys.argv[1:] else extract()) else 1)
