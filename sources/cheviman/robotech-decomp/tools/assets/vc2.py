"""The game's VC2 files and what every extractor of tools/assets/ shares.

A VC2 file (Media/vcResources/xbox/<class>/*.pak, *.lvl, *.txr, *.spt) is the magic "VC2\\x1a", a word
and one engine object, which holds the others. An engine object's record (vcObjectLoad, 0x110E90):

    u32 present     0: no object
    s32 index       0 or more: the object of that number among the ones the file has made; -1: a new one
    u32 class       CLASSES
    u32 flags       bit 0: only the name is here
    u16 length, the name with its 0, 16 bytes, the file on a multiple of 4
    u32 stamp       nothing reads it
    u32 version
    u32 end         the offset in the file where the record ends
    ...             what the class's Load reads, and for some a chunk: "VC \\x1a", a version, its end

What a record holds is known only to its class's Load, so the records inside one whose class no reader
follows are found by their headers (`records`), each one checked: a class, a name of the length given,
an end inside its parent.

The extracted assets go to assets/<kind>/ with an index (`Index`): one line per record of the game's
files, with the file it was extracted to. A record whose name and bytes another record has (a level
carries its own copy of what it uses) shares that file.
"""
import collections, glob, hashlib, os, struct

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GAME = os.environ.get("ROBOTECH_GAME") or os.path.join(REPO, "game")
MEDIA = os.path.join(GAME, "Media")
RESOURCES = os.path.join(MEDIA, "vcResources", "xbox")
SOUNDS = os.path.join(MEDIA, "Sounds", "XBOX")
ASSETS = os.environ.get("ROBOTECH_ASSETS") or os.path.join(REPO, "assets")

CLASSES = {0x01: "vcTexture", 0x02: "vcMaterial", 0x03: "vcLight", 0x04: "vcSpline", 0x05: "vcSplineObject",
           0x06: "vcMesh", 0x07: "vcObject", 0x08: "vcSceneExport", 0x09: "vcMotionFiles", 0x0A: "vcMultiSub",
           0x0B: "vcParticleSystem", 0x0C: "vcMultiSubObject", 0x0D: "vcGeometryTrail", 0x0E: "vcTerrain",
           0x0F: "vcSnd", 0x10: "vcRefObject", 0x11: "vcSkybox", 0x12: "vcStringManager", 0x13: "vcWater",
           0x14: "vcShadow", 0x15: "vcSpaceScene", 0x16: "vcLineEffect", 0x17: "vcSkyScene",
           0x18: "vcLensFlare", 0x1A: "vcVolumeObject", 0x1B: "vcMusic", 0x1C: "vcPak", 0x1D: "vcSound",
           0x1E: "vcBeamParticleSystem", 0x1F: "vcDecalMgr", 0x20: "gcLevel", 0x21: "gcComponent",
           0x22: "gcAIData", 0x30: "vcPhysiqueManager", 0x31: "vcSFXBank"}
CLASS_NUMBER = {name: number for number, name in CLASSES.items()}

Record = collections.namedtuple("Record", "at cls flags name words stamp version payload end")


def game_files():
    """The game's VC2 files as (container, path), the container being "vcPak/main", "gcLevel/m101_f"..."""
    out = []
    for folder in sorted(os.listdir(RESOURCES)):
        for path in sorted(glob.glob(os.path.join(RESOURCES, folder, "*"))):
            if open(path, "rb").read(4) == b"VC2\x1a":
                name = os.path.basename(path).rsplit(".", 1)[0]
                out.append(("%s/%s" % (folder, name), path))
    return out


def record_at(d, p, limit=None):
    """The record whose header starts at p, or None when what is there is not a new object's header."""
    limit = len(d) if limit is None else limit
    if p + 20 > limit or d[p:p + 8] != b"\x01\0\0\0\xff\xff\xff\xff":
        return None
    cls, flags, n = struct.unpack_from("<IIH", d, p + 8)
    name = d[p + 18:p + 18 + n]
    if cls not in CLASSES or flags >= 0x100 or not 0 < n <= 0x80 or name[-1:] != b"\0" or \
            not all(32 <= c < 127 for c in name[:-1]):
        return None
    q = p + 18 + n
    words = d[q:q + 16]
    q = (q + 16 + 3) & ~3
    if flags & 1:
        return Record(p, cls, flags, name[:-1].decode("ascii"), words, None, None, q, q)
    if q + 12 > limit:
        return None
    stamp, version, end = struct.unpack_from("<III", d, q)
    if not q + 12 <= end <= limit:
        return None
    return Record(p, cls, flags, name[:-1].decode("ascii"), words, stamp, version, q + 12, end)


def records(d, start=8, end=None, cls=None, nested=True):
    """Every record between start and end, found by its header, in the file's order. `nested`: the ones
    inside another too. `cls`: only that class (the others are still walked into)."""
    end = len(d) if end is None else end
    p = start
    while True:
        p = d.find(b"\x01\0\0\0\xff\xff\xff\xff", p)
        if p < 0 or p >= end:
            return
        r = record_at(d, p, end)
        if r is None:
            p += 4
            continue
        if cls is None or r.cls == cls:
            yield r
        p = r.payload if nested else r.end


def chunk(d, p):
    """A chunk's header at p: (version, where its data starts, where it ends)."""
    tag, version, end = struct.unpack_from("<4sII", d, p)
    if tag != b"VC \x1a":
        raise ValueError("no chunk at 0x%X" % p)
    return version, p + 12, end


def safe(name):
    """A record's name as a file's: the game's names are paths and file names of the artists' machines."""
    keep = "".join(c if c.isalnum() or c in "-_." else "_" for c in name.replace("\\", "/").split("/")[-1])
    return keep.lower() or "unnamed"


class Index:
    """assets/<kind>/index.txt: a line per record, `container offset name file`, in the files' order.

    `place` gives the file a record is extracted to: the same name and bytes, the same file; the same
    name with other bytes, the name with a number."""

    def __init__(self, kind):
        self.kind, self.root = kind, os.path.join(ASSETS, kind)
        self.lines, self.by_content, self.taken = [], {}, collections.Counter()

    def place(self, container, record, raw, ext, folder=None):
        """(relative path, True when this record is the first with these bytes and the file is to be
        written). `raw`: the record's bytes that decide whether two are the same asset."""
        key = (record.name, hashlib.sha1(raw).digest())
        new = key not in self.by_content
        if new:
            folder = container.split("/")[-1] if folder is None else folder
            stem = "%s/%s" % (folder, safe(record.name))
            self.taken[stem] += 1
            if self.taken[stem] > 1:
                stem += ".%d" % self.taken[stem]
            self.by_content[key] = stem + ext
        self.lines.append((container, record.at, record.name, self.by_content[key]))
        return self.by_content[key], new

    def path(self, relative):
        full = os.path.join(self.root, *relative.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        return full

    def save(self):
        os.makedirs(self.root, exist_ok=True)
        with open(os.path.join(self.root, "index.txt"), "w", encoding="utf-8", newline="\n") as f:
            for container, at, name, rel in self.lines:
                f.write("%s\t0x%X\t%s\t%s\n" % (container, at, name, rel))

    @staticmethod
    def load(kind):
        with open(os.path.join(ASSETS, kind, "index.txt"), encoding="utf-8") as f:
            return [(c, int(at, 16), name, rel) for c, at, name, rel in
                    (line.rstrip("\n").split("\t") for line in f)]


if __name__ == "__main__":
    # The census: records by class over every file of the game.
    count, versions = collections.Counter(), collections.defaultdict(set)
    for container, path in game_files():
        d = open(path, "rb").read()
        for r in records(d):
            count[r.cls] += 1
            versions[r.cls].add(r.version)
    for number in sorted(count):
        print("0x%02X %-22s %6d  version %s" % (number, CLASSES[number], count[number],
                                                 ", ".join(str(v) for v in sorted(versions[number]))))
