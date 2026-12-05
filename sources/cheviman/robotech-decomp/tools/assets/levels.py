"""The game's levels: each gcLevel (Media/vcResources/xbox/gcLevel/*.lvl) as assets/levels/<level>.txt.

    py -3 tools/assets/levels.py             writes assets/levels/<level>.txt, the 59
    py -3 tools/assets/levels.py m101_f      only that one
    py -3 tools/assets/levels.py --check     builds every .lvl again from its text: the game's bytes

The text holds the gcLevel's own part: its settings and the whole tree of its game objects (nodes,
entities, structures, components, triggers, actions), every field by name. Not the level's vcPak nor
the engine objects inside game objects (textures, meshes, models, sounds: other extractors own those
bytes): where the level holds one, the text says which (`vcMesh "name"`), and the check takes its
bytes from the game's file at the place the text has reached.

tools/level_dump.py reads every record field by field, a function a type. Here its reading words
(u32, s32, f32, floats, words, text) also write down what they read, where, and as what, so a record
in the text is its fields in the file's order and building it again is writing them back in that
order; no type has a writer of its own. A field's name is the one level_dump gives the value read
(the reader hands the value back with its field attached, and the name is taken from the record's
field list once the type's function ends); one it gives no name is `<kind>_at_<offset in the
record>`. Bytes a type's function steps over without reading are a field too, in hexadecimal.

    file_word = 1                                   the word after the file's magic
    level: gcLevel "m101_f"                         an engine object written here: the gcLevel
      vc = flags 0 stamp 0x3CDC28C1 version 15      its header (the end is where its block ends)
      pak: vcPak "m101_f"                           an engine object: its bytes are the game's file's
      fog_start = 100.0                             a float, the shortest text that gives its 32 bits
      fog_colour = 0x00808080                       a word: decimal under 0x10000, hexadecimal over
      music = "level1" 64                           a text in 64 bytes; ~6c64 after it: what follows
                                                    its 0 in those bytes (to the last one not 0)
      root: FolderNode "Root"                       a game object written here, its block below
        record = family 11 type 0 unread 0 versions 3 1
        position = (0.0, 0.0, 0.0)                  floats read together
        timers = [0xFFFFFFFF, 0, 3]                 words read together
        bytes_470 = hex 0011223344556677            bytes as they are
        target -> #812 PathNode "path03"            the object number 812 of the file, made before
        target -> none                              no object
        sound: vcSound "boom.wav" by name           an engine object the game gets by its name
        child: ModelNode "tree"
          blob = hex 01000000ffff...                a record level_dump does not read to its end, whole
    trailer = hex 00000000                          what the file has after the gcLevel

A float no decimal text gives back (a NaN, an infinite) is f#7FC00000. The objects of a file are
numbered together, engine objects and game objects, in the order the file makes them: a reference's
number is that, and what follows it in the line says what the object is and is not read back.
"""
import collections, glob, json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import vc2
import level_dump
from level_dump import Level, Thing, Ref, Wrong, LOADERS, HAS_LOAD, type_name

LEVELS = os.path.join(vc2.RESOURCES, "gcLevel")
OUT = os.path.join(vc2.ASSETS, "levels")

# The words a type's function reads without giving them a name, in the order it reads them: by family,
# or by (family, type) when the type reads more.
UNNAMED_WORDS = {11: ("children",), (11, 14): ("children", "count"), (11, 15): ("children", "count"),
                 (11, 17): ("children", "events"), 8: ("listed",)}


# ---- a value as text and back: 32-bit words, floats, texts in a fixed size, bytes

_float_text = {}


def float_text(raw):
    """Four bytes as the shortest decimal text that packs back to them, or f#<the word> when none does."""
    s = _float_text.get(raw)
    if s is None:
        x = struct.unpack("<f", raw)[0]
        s = "f#%08X" % struct.unpack("<I", raw)[0]
        if x == x and x not in (float("inf"), float("-inf")):
            for digits in range(1, 10):
                t = "%.*g" % (digits, x)
                try:
                    if struct.pack("<f", float(t)) == raw:
                        s = repr(float(t))
                        break
                except OverflowError:                       # the largest floats, rounded up
                    pass
        _float_text[raw] = s
    return s


def word_text(raw, signed=False):
    v = struct.unpack("<i" if signed else "<I", raw)[0]
    return "%d" % v if signed or v < 0x10000 else "0x%08X" % v


def fixed_text(raw):
    """A text in len(raw) bytes: the text to its 0, the size, and what follows the 0 when it is not 0s."""
    zero = raw.find(b"\0")
    if zero < 0:
        return "%s %d" % (json.dumps(raw.decode("latin-1"), ensure_ascii=False), len(raw))
    s = "%s %d" % (json.dumps(raw[:zero].decode("latin-1"), ensure_ascii=False), len(raw))
    tail = raw[zero + 1:].rstrip(b"\0")
    return s + " ~" + tail.hex() if tail else s


def value_text(kind, raw):
    """What a field read as `kind` holds, as the text file writes it."""
    if kind == "text":
        s = fixed_text(raw)
    elif kind == "hex":
        s = "hex " + raw.hex()
    elif kind in ("u32", "s32"):
        s = word_text(raw, kind == "s32")
    elif kind == "f32":
        s = float_text(raw)
    elif kind == "floats":
        s = "(" + ", ".join(float_text(raw[i:i + 4]) for i in range(0, len(raw), 4)) + ")"
    else:
        s = "[" + ", ".join(word_text(raw[i:i + 4]) for i in range(0, len(raw), 4)) + "]"
    return s if value_bytes(s) == raw else "hex " + raw.hex()


_decoder = json.JSONDecoder()


def value_bytes(s):
    """The bytes of a value of the text file."""
    if s.startswith('"'):
        text, at = _decoder.raw_decode(s)
        rest = s[at:].split()
        b, n = text.encode("latin-1"), int(rest[0])
        if len(b) < n:
            b += b"\0" + (bytes.fromhex(rest[1][1:]) if len(rest) > 1 else b"")
        return b.ljust(n, b"\0")
    if s.startswith("hex"):
        return bytes.fromhex(s[3:])
    out = b""
    for token in s.strip("()[]").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            out += struct.pack("<I", int(token, 0) & 0xFFFFFFFF)
        except ValueError:
            out += struct.pack("<I", int(token[2:], 16)) if token.startswith("f#") else \
                struct.pack("<f", float(token))
    return out


def vc_header(at, cls, flags, name, words=b"", tail=None):
    """An engine object's header written at `at`, without its end: `tail` is (stamp, version), or None
    for one the game gets by its name."""
    b = struct.pack("<IiIIH", 1, -1, cls, flags, len(name) + 1) + name.encode("latin-1") + b"\0"
    b += words.ljust(16, b"\0")
    b += b"\0" * (-(at + len(b)) & 3)
    return b if tail is None else b + struct.pack("<II", *tail)


# ---- what the reader writes down

class Field:
    """Bytes of a record read as one value."""
    __slots__ = ("kind", "at", "end", "name")

    def __init__(self, kind, at, end, name=None):
        self.kind, self.at, self.end, self.name = kind, at, end, name


class Link:
    """A reference: none, an object made before (its number), or an engine object the file holds here
    (`thing`), whole or by its name."""
    __slots__ = ("at", "end", "present", "index", "thing", "name")

    def __init__(self, at, end, present=0, index=None, thing=None):
        self.at, self.end, self.present, self.index, self.thing, self.name = at, end, present, index, thing, None


class Rec:
    """A game object's record: its header and what its type's function read, in order."""
    __slots__ = ("at", "end", "body", "thing", "unread", "pad", "versions", "items", "blob", "name")

    def __init__(self, at, thing):
        self.at, self.thing, self.items, self.blob, self.name = at, thing, [], False, None


class _Word(int):
    pass


class _Float(float):
    pass


class _Tuple(tuple):
    pass


class _Text(str):
    pass


class TextLevel(Level):
    """level_dump's reader, writing down every value it reads: `top` is the gcLevel's own items."""

    def __init__(self, path):
        self.stack, self.quiet = [], 0
        Level.__init__(self, path)

    # ---- the file's words, each handed back with its field
    def _field(self, kind, n, value):
        f = Field(kind, self.p, self.p + n)
        if len(self.d) < f.end:
            raise Wrong("past the file's end")
        self.p = f.end
        if not self.quiet:
            self.stack[-1].append(f)
        value.field = f
        return value

    def u32(self):
        return self._field("u32", 4, _Word(struct.unpack_from("<I", self.d, self.p)[0]))

    def s32(self):
        return self._field("s32", 4, _Word(struct.unpack_from("<i", self.d, self.p)[0]))

    def f32(self):
        return self._field("f32", 4, _Float(struct.unpack_from("<f", self.d, self.p)[0]))

    def floats(self, n):
        return self._field("floats", 4 * n, _Tuple(struct.unpack_from("<%df" % n, self.d, self.p)))

    def words(self, n):
        return self._field("words", 4 * n, _Tuple(struct.unpack_from("<%dI" % n, self.d, self.p)))

    def text(self, n):
        return self._field("text", n, _Text(self.d[self.p:self.p + n].split(b"\0")[0].decode("latin-1")))

    # ---- an engine object's reference: level_dump's, written down as one item
    def vc(self, walk=None):
        at = self.p
        self.quiet += 1
        try:
            v = Level.vc(self, walk)
        finally:
            self.quiet -= 1
        if not self.quiet:
            if v is None:
                item = Link(at, self.p)
            elif isinstance(v, Ref):
                item = Link(at, self.p, struct.unpack_from("<I", self.d, at)[0], v.index)
            else:
                item = Link(at, self.p, 1, None, v)
            self.stack[-1].append(item)
        return v

    # ---- a game object's reference (level_dump's `game`, the header and the record written down)
    def game(self):
        d, at = self.d, self.p
        present = struct.unpack_from("<I", d, at)[0]
        if present == 0:
            self.p = at + 4
            self.stack[-1].append(Link(at, self.p))
            return None
        index = struct.unpack_from("<i", d, at + 4)[0]
        if index >= 0:
            self.p = at + 8
            self.stack[-1].append(Link(at, self.p, present, index))
            return self.ref(index)
        t = Thing("game", at)
        t.family, t.type, unread = struct.unpack_from("<III", d, at + 8)
        p = (at + 20 + 3) & ~3
        fv, tv, t.end = struct.unpack_from("<III", d, p)
        t.fields += [("family_version", fv), ("version", tv)]
        self.records.append(t)
        if not (0 < t.family < 14 and t.type < 127 and at < t.end <= len(d)):
            raise Wrong("no game object's header at 0x%X" % at)
        r = Rec(at, t)
        r.unread, r.pad, r.versions, r.body, r.end = unread, d[at + 20:p], (fv, tv), p + 12, t.end
        if present != 1 or index != -1:
            r.blob = True
        self.stack[-1].append(r)
        self.stack.append(r.items)
        self.p = r.body
        load = LOADERS.get((t.family, t.type)) or LOADERS.get(t.family)
        if load is None or not HAS_LOAD.get((t.family, t.type), False):
            t.ok, t.note = False, "no loader"
        else:
            try:
                load(self, t, fv, tv)
                if self.p != t.end:
                    t.ok, t.note = False, "read to 0x%X, ends at 0x%X" % (self.p, t.end)
            except (Wrong, struct.error, IndexError) as e:
                t.ok, t.note = False, "%s" % e
        del self.stack[self.stack.index(r.items):]
        if t.ok:
            self.finish(r)
        if not t.ok:
            self.bad.append(t)
            r.blob = True
        self.p = t.end
        return t

    def finish(self, r):
        """A record read to its end: its items named, and the bytes no item covers made fields."""
        t = r.thing
        r.items = self.cover(r.items, r.body, r.end, r.at)
        if r.items is None:
            t.ok, t.note = False, "read out of order"
            return
        if getattr(t.name, "field", None) is not None:
            t.name.field.name = "name"

        def give(path, v):
            f = getattr(v, "field", None)
            if f is not None:
                if f.name is None:
                    f.name = path
            elif isinstance(v, dict):
                for k, x in v.items():
                    give("%s.%s" % (path, k), x)
            elif isinstance(v, (list, tuple)):
                for i, x in enumerate(v):
                    give("%s[%d]" % (path, i), x)

        for k, v in t.fields:
            give(k, v)
        for f in r.items:                                   # bytes level_dump takes from the file itself
            if isinstance(f, Field) and f.kind == "hex":
                told = self.d[f.at:f.end].hex()
                f.name = next((k for k, v in t.fields if isinstance(v, str) and v == told), f.name)
        links = [i for i in r.items if not isinstance(i, Field)]
        if len(links) == len(t.parts):
            for i, (what, _) in zip(links, t.parts):
                i.name = what
        spare = list(UNNAMED_WORDS.get((t.family, t.type)) or UNNAMED_WORDS.get(t.family) or ())
        points = [0, 0]
        for f in r.items:
            if not isinstance(f, Field) or f.name is not None:
                continue
            if f.kind == "u32" and spare:
                f.name = spare.pop(0)
            elif f.kind == "floats" and (t.family, t.type) == (11, 14):     # a path's points, then their two more
                which = f.end - f.at == 8
                f.name = "points[%d]%s" % (points[which], ".scale" if which else "")
                points[which] += 1
            elif f.kind == "words" and (t.family, t.type) == (9, 32):
                f.name = "unread_words"
            else:
                f.name = "%s_at_%X" % ({"u32": "word", "s32": "word", "f32": "float"}.get(f.kind, f.kind), f.at - r.at)

    def cover(self, items, start, end, base):
        """The items with a field of bytes wherever they leave a hole between start and end (named by
        its offset from `base`); None when they are not one after the other."""
        out, p = [], start
        for i in items:
            if i.at < p:
                return None
            if i.at > p:
                out.append(Field("hex", p, i.at, "bytes_at_%X" % (p - base)))
            out.append(i)
            p = i.end
        if p > end:
            return None
        if p < end:
            out.append(Field("hex", p, end, "bytes_at_%X" % (p - base)))
        return out

    # ---- the file
    def read(self):
        d = self.d
        if d[:4] != b"VC2\x1a":
            raise Wrong("not a VC2 file")
        r = vc2.record_at(d, 8)
        if r is None or r.cls != vc2.CLASS_NUMBER["gcLevel"] or r.flags & 1:
            raise Wrong("no gcLevel at 8")
        if vc_header(8, r.cls, r.flags, r.name, r.words, (r.stamp, r.version)) != d[8:r.payload - 4]:
            raise Wrong("the gcLevel's header is not the one its fields give")
        self.header = r
        t = Thing("vc", 8)
        t.cls, t.name, t.end = r.cls, r.name, r.end
        t.fields += [("flags", r.flags), ("version", r.version)]
        self.add(t)
        self.level, self.top, self.p = t, [], r.payload
        self.stack = [self.top]
        self.gclevel(t)
        self.top = self.cover(self.top, r.payload, r.end, 8)
        if self.top is None:
            raise Wrong("the gcLevel is read past its end")
        self.p = t.end
        self.trailer = struct.unpack_from("<I", d, self.p)[0] if self.p + 4 <= len(d) else None

    def gclevel(self, t):
        """gcLevel_Load (0x273B0) as level_dump's `gclevel` reads it, each setting's field named."""
        v, s = t.get("version"), self.settings

        def S(name, value):
            value.field.name = name
            s.append((name, value))

        if v > 3:
            self.pak = self.vc()
            self.top[-1].name = "pak"
        S("light_colour", self.floats(4))
        if v >= 6:
            S("object_colour", self.floats(4))
        if v >= 8:
            S("vertex_colour", self.floats(4))
        S("fog_start", self.f32())
        S("fog_end", self.f32())
        S("fog_colour", self.u32())
        S("near_plane", self.f32())
        S("far_plane", self.f32())
        S("vector_08", self.floats(3))
        S("vector_18", self.floats(3))
        S("float_14", self.f32())
        if v != 0:
            S("bounds_min", self.floats(3))
            S("bounds_max", self.floats(3))
            if v > 1:
                S("fog_on", self.u32())
            if v > 2:
                S("timed", self.u32())
            if v > 4:
                S("words_90", self.words(32))
            if v > 6:
                S("word_8C", self.u32())
        if v >= 9:
            S("word_110", self.s32())
        if v >= 10:
            S("word_114", self.u32())
            S("word_118", self.u32())
        if v >= 12:
            S("word_11C", self.u32())
        if v >= 15:
            S("word_120", self.s32())
        if v >= 11:
            S("music", self.text(64))
        if v >= 13:
            S("name_1A4", self.text(64))
        if v >= 14:
            S("music_alternate", self.text(64))
        self.root_at = self.p
        self.root = self.game()
        self.top[-1].name = "root"


# ---- the text

def label(t):
    if t is None:
        return "(not made yet)"
    if t.kind == "vc":
        return "%s %s" % (vc2.CLASSES.get(t.cls, "class_0x%X" % t.cls), json.dumps(t.name, ensure_ascii=False))
    return "%s %s" % (type_name(t.family, t.type), json.dumps(str(t.name), ensure_ascii=False))


def write_items(L, items, depth, lines, count):
    d, pre = L.d, "  " * depth
    for i in items:
        if isinstance(i, Field):
            lines.append("%s%s = %s" % (pre, i.name, value_text(i.kind, d[i.at:i.end])))
            count["fields"] += 1
            if "_at_" in i.name:
                count["unnamed fields"] += 1
            if i.kind == "hex":
                count["byte fields"] += 1
        elif isinstance(i, Link):
            name = i.name or "link_at_%X" % i.at
            if i.thing is not None:
                t = i.thing
                if not t.by_name:
                    lines.append("%s%s: %s" % (pre, name, label(t)))
                    count["engine objects"] += 1
                    continue
                flags = t.get("flags")
                q = i.at + 18 + len(t.name) + 1
                words = d[q:q + 16].rstrip(b"\0")
                line = "%s%s: %s by name" % (pre, name, label(t))
                if flags != 1:
                    line += " flags 0x%X" % flags
                if words:
                    line += " words %s" % words.hex()
                if vc_header(i.at, t.cls, flags, t.name, words) != d[i.at:i.end]:
                    raise Wrong("the header at 0x%X is not the one its fields give" % i.at)
                lines.append(line)
                count["engine objects by name"] += 1
            elif i.index is None:
                lines.append("%s%s -> none" % (pre, name))
            else:
                other = L.objects[i.index] if i.index < len(L.objects) else None
                lines.append("%s%s -> #%d%s %s" % (pre, name, i.index, "" if i.present == 1 else "/%d" % i.present,
                                                   label(other)))
        else:
            t = i.thing
            lines.append("%s%s: %s" % (pre, i.name or "record_at_%X" % i.at, label(t)))
            if i.blob:
                lines.append("%s  blob = hex %s" % (pre, d[i.at:i.end].hex()))
                count["blob", t.family, t.type] += 1
                continue
            count["text", t.family, t.type] += 1
            head = "%s  record = family %d type %d unread %d versions %d %d" % ((pre, t.family, t.type, i.unread) + i.versions)
            if i.pad.strip(b"\0"):
                head += " pad %s" % i.pad.hex()
            lines.append(head)
            write_items(L, i.items, depth + 1, lines, count)


def extract(path, count):
    """A level's file as the text file's lines."""
    L = TextLevel(path)
    r, d = L.header, L.d
    lines = ["# %s: the gcLevel's settings and game objects (tools/assets/levels.py)." % os.path.basename(path),
             "file_word = %s" % word_text(d[4:8]),
             "level: gcLevel %s" % json.dumps(r.name),
             "  vc = flags %d stamp 0x%08X version %d%s" % (r.flags, r.stamp, r.version,
                                                           " words " + r.words.hex() if r.words.strip(b"\0") else "")]
    write_items(L, L.top, 1, lines, count)
    if len(d) > r.end:
        lines.append("trailer = hex %s" % d[r.end:].hex())
    return lines


# ---- the file again from the text

def split(s):
    """A line as (what it is, its name, the rest): "=" a field, "->" a reference, ":" an object."""
    best = None
    for mark, kind in ((" = ", "="), (" -> ", "->"), (": ", ":")):
        at = s.find(mark)
        if at >= 0 and (best is None or at < best[0]):
            best = (at, kind, mark)
    if best is None:
        raise ValueError("not a line of a level's text: %r" % s[:80])
    at, kind, mark = best
    return kind, s[:at], s[at + len(mark):]


def build(text, game):
    """The .lvl file's bytes from its text; `game`: the game's file, for the engine objects' bytes."""
    lines = []
    for line in text.split("\n"):
        s = line.lstrip(" ")
        if s and not s.startswith("#"):
            lines.append(((len(line) - len(s)) // 2, s))
    out = bytearray(b"VC2\x1a")

    def items(i, depth):
        while i < len(lines) and lines[i][0] == depth:
            kind, name, rest = split(lines[i][1])
            i += 1
            if kind == "=":
                out.extend(value_bytes(rest))
            elif kind == "->":
                if rest == "none":
                    out.extend(struct.pack("<I", 0))
                else:
                    number, _, present = rest.split(" ", 1)[0][1:].partition("/")
                    out.extend(struct.pack("<Ii", int(present or 1), int(number)))
            else:
                cls = rest.split(" ", 1)[0]
                block = i < len(lines) and lines[i][0] > depth
                if cls in vc2.CLASS_NUMBER:
                    obj_name, at = _decoder.raw_decode(rest[len(cls) + 1:])
                    extra = rest[len(cls) + 1 + at:].split()
                    if block:                                   # written here: its header, its items, its end
                        w = lines[i][1].split()
                        words = bytes.fromhex(w[9]) if len(w) > 9 else b""
                        out.extend(vc_header(len(out), vc2.CLASS_NUMBER[cls], int(w[3]), obj_name, words,
                                             (int(w[5], 0), int(w[7]))))
                        end = len(out)
                        out.extend(b"\0\0\0\0")
                        i = items(i + 1, depth + 1)
                        struct.pack_into("<I", out, end, len(out))
                    elif extra[:2] == ["by", "name"]:
                        flags = int(extra[extra.index("flags") + 1], 0) if "flags" in extra else 1
                        words = bytes.fromhex(extra[extra.index("words") + 1]) if "words" in extra else b""
                        out.extend(vc_header(len(out), vc2.CLASS_NUMBER[cls], flags, obj_name, words))
                    else:                                       # the game's file's, at the place reached
                        r = vc2.record_at(game, len(out))
                        if r is None or r.name != obj_name or vc2.CLASSES[r.cls] != cls or r.flags & 1:
                            raise ValueError("the game's file has no %s %r at 0x%X" % (cls, obj_name, len(out)))
                        out.extend(game[r.at:r.end])
                elif block and lines[i][1].startswith("record = "):
                    w = lines[i][1].split()
                    out.extend(struct.pack("<IiIII", 1, -1, int(w[3]), int(w[5]), int(w[7])))
                    out.extend(bytes.fromhex(w[12]) if len(w) > 12 else b"\0" * (-len(out) & 3))
                    out.extend(struct.pack("<II", int(w[9]), int(w[10])))
                    end = len(out)
                    out.extend(b"\0\0\0\0")
                    i = items(i + 1, depth + 1)
                    struct.pack_into("<I", out, end, len(out))
                else:                                           # a record kept whole
                    i = items(i, depth + 1)
        return i

    if items(0, 0) != len(lines):
        raise ValueError("lines left over")
    return bytes(out)


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    paths = sorted(glob.glob(os.path.join(LEVELS, "*.lvl")))
    if names:
        paths = [p for p in paths if os.path.basename(p)[:-4] in names]
    if "--check" in sys.argv:
        same = 0
        for path in paths:
            name = os.path.basename(path)[:-4]
            game = open(path, "rb").read()
            try:
                built = build(open(os.path.join(OUT, name + ".txt"), encoding="utf-8").read(), game)
            except (OSError, ValueError, struct.error, IndexError) as e:
                print("%s: not built: %s" % (name, e))
                continue
            if built == game:
                same += 1
                continue
            at = next((i for i, (a, b) in enumerate(zip(built, game)) if a != b), min(len(built), len(game)))
            print("%s: differs at 0x%X (built %d bytes, the game's %d): built %s, the game's %s" % (
                name, at, len(built), len(game), built[at:at + 8].hex(), game[at:at + 8].hex()))
        print("levels: %d of %d built from %s are identical to the game's" % (
            same, len(paths), os.path.relpath(OUT, vc2.REPO)))
        sys.exit(0 if same == len(paths) else 1)
    os.makedirs(OUT, exist_ok=True)
    count, size = collections.Counter(), 0
    for path in paths:
        lines = extract(path, count)
        out = os.path.join(OUT, os.path.basename(path)[:-4] + ".txt")
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        size += os.path.getsize(out)
    text = sum(n for k, n in count.items() if k[0] == "text")
    blob = sum(n for k, n in count.items() if k[0] == "blob")
    print("levels: %d levels to %s, %d bytes of text" % (len(paths), os.path.relpath(OUT, vc2.REPO), size))
    print("  %d records as fields, %d kept whole in hexadecimal" % (text, blob))
    print("  %d fields: %d with no name of level_dump's, %d of bytes no type's function reads" % (
        count["fields"], count["unnamed fields"], count["byte fields"]))
    print("  %d engine objects left to their extractors, %d by name" % (
        count["engine objects"], count["engine objects by name"]))
    for key in sorted(k for k in count if k[0] == "blob"):
        print("  kept whole: %-32s %5d of %d" % (type_name(key[1], key[2]), count[key],
                                               count[key] + count["text", key[1], key[2]]))


if __name__ == "__main__":
    main()
