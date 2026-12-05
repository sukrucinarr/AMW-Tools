"""The game's textures: every vcTexture (class 0x01, version 7) of every VC2 file, as PNG.

    py -3.14 tools/assets/textures.py            extracts to assets/textures/
    py -3.14 tools/assets/textures.py --check    rebuilds every record from the extracted files alone and
                                                 compares it with the game's bytes

A vcTexture record's payload (vcTexture_Load 0x118360, vcTexture_LoadChunk 0x13EB90):

    u32 flags, u32 word, u32 frame_count, f32 value
    frame_count x object reference (u32 present; s32 index: -1 a new record follows, else the number of an
                                    earlier object of the file)
    chunk "VC \\x1a", u32 1, u32 end
    only when frame_count is 0: u32 width, u32 height, u32 mip_levels, u32 format (an Xbox D3DFORMAT),
                                mip_levels x { u32 byte_size, data }

A texture with frames has no pixels of its own: it is an animation (the artists' .ifl, an image file list)
and its objects are its frames, textures too. ObjectCacheGetEntryAtTime (0x1182A0) picks the frame of a
moment: the moment modulo frame_count, or back and forth over the list with flags bit 0x20.

flags, by the code: 0x20 an animation that plays back and forth; 0x200 the texture is bound with its U and
V addresses clamped instead of wrapped, 0x800 with point filtering instead of linear (TextureStageBind
0x117850; no texture of the game has 0x800). By the data, not by any code read: 0x01 goes with every format
that has alpha and with none of the others, 0x02 with every texture of a single level and no other.
0x10, 0x1000 and 0x10000 are not known. word follows the format in every record: 0 for the two 32-bit
ones, 1 DXT1, 3 DXT3, 4 DXT5. value is 1.0 but in four records (0.25, 0.3); what reads it is not known.

What is extracted, under assets/textures/:

    <container>/<name>.png        level 0, RGBA. X8R8G8B8 has its unused byte 0 in every texture of the
                                  game: its PNG is opaque and the byte is written back as 0
    <container>/<name>.mips.png   the other levels, when there are any: 1..n side by side, left to right,
                                  top-aligned, the rest transparent
    textures.txt                  everything that is not pixels (TEXT_HEADER)
    index.txt                     vc2.Index: the file of every record of the game

The two 32-bit formats are swizzled on Xbox (the pixel x, y is at the offset whose bits are x's and y's
interleaved, x's first; the longer side's spare bits follow): the PNG is unswizzled and --check swizzles
it back, to the same bytes. DXT1, DXT3 and DXT5 are decoded, with the reference decode's rounding: the
565 endpoints widened by repeating their top bits, the colours between as (2*c0 + c1) / 3 and
(c0 + c1) / 2 in whole numbers, DXT5's alphas between as ((7 - i)*a0 + i*a1) / 7 and
((5 - i)*a0 + i*a1) / 5 in whole numbers. A decode loses the block's bytes (the order of the endpoints,
which of two equal colours a pixel points at, the pixels of a block outside a level smaller than 4), so
--check does what can be done: it encodes the PNG again (`encode_colour`, `encode_alpha`: the endpoints
and indices that decode to the same 16 pixels), requires that both the encoded blocks and the game's
decode to the PNG's pixels exactly, and counts the blocks that came out as the game's bytes.

The stored levels of the 32-bit textures are each the level above averaged 2x2, rounded ((sum + 2) / 4),
in every one of the 79 that have levels; the DXT ones are near that and compressed again.

The PNG files are written and read with Pillow when this interpreter imports it, else by the code here.
"""
import collections, hashlib, itertools, os, struct, sys, zlib

import numpy as np
try:
    from PIL import Image
except ImportError:                 # a Pillow built for another interpreter: the PNG code below does it
    Image = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc2

FORMATS = {0x06: "A8R8G8B8", 0x07: "X8R8G8B8", 0x0C: "DXT1", 0x0E: "DXT3", 0x0F: "DXT5"}
FORMAT_NUMBER = {name: number for number, name in FORMATS.items()}
BLOCK_BYTES = {"DXT1": 8, "DXT3": 16, "DXT5": 16}

TEXT_HEADER = """\
# The game's textures: what the PNG files do not hold. Columns are separated by tabs.
#
# A texture with pixels, one line per extracted file:
#   path  format  width  height  mip_levels  flags  word  value
# An animation (a texture whose objects are its frames; no file is extracted for it, its path stands
# for it in index.txt):
#   path  frames  frame_count  flags  word  value  frame...
#   a frame is the path of a texture; path@N when the file has it as a reference to its object number N,
#   an earlier one, instead of a record of its own; - for no object
# A record of the game's files (the 16 bytes and the stamp of its header, which differ between records
# that share a file):
#   record  container  offset  header_words  stamp
"""


# ---------------------------------------------------------------------------------------------------------
# PNG: Pillow when this interpreter has it, else 8-bit RGBA written and read here

def png_write(path, image):
    if Image is not None:
        Image.fromarray(image, "RGBA").save(path)
        return
    h, w = image.shape[:2]
    rows = image.reshape(h, w * 4)
    # One filter for the whole picture, the one that leaves the smallest numbers: none, the pixel to
    # the left taken off, or the row above.
    left, above = rows.copy(), rows.copy()
    left[:, 4:] -= rows[:, :-4]
    above[1:] -= rows[:-1]
    kind, best = min(enumerate((rows, left, above)),
                     key=lambda c: int(np.minimum(c[1], 256 - c[1].astype(np.int32)).sum()))
    data = np.empty((h, w * 4 + 1), np.uint8)
    data[:, 0], data[:, 1:] = kind, best

    def part(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
                part(b"IDAT", zlib.compress(data.tobytes(), 6)) + part(b"IEND", b""))


def png_read(path):
    if Image is not None:
        return np.array(Image.open(path).convert("RGBA"))
    d = open(path, "rb").read()
    p, packed = 8, b""
    while p < len(d):
        size, tag = struct.unpack_from(">I4s", d, p)
        if tag == b"IHDR":
            w, h, depth, colour, _, _, interlace = struct.unpack_from(">IIBBBBB", d, p + 8)
            if (depth, colour, interlace) != (8, 6, 0):
                raise ValueError("%s: without Pillow only 8-bit RGBA PNG files are read" % path)
        elif tag == b"IDAT":
            packed += d[p + 8:p + 8 + size]
        p += 12 + size
    data = np.frombuffer(zlib.decompress(packed), np.uint8).reshape(h, w * 4 + 1)
    rows = data[:, 1:].copy()
    for y in range(h):
        kind = data[y, 0]
        above = rows[y - 1] if y else np.zeros(w * 4, np.uint8)
        if kind == 1:
            rows[y] = np.cumsum(rows[y].reshape(w, 4), axis=0, dtype=np.uint8).reshape(-1)
        elif kind == 2:
            rows[y] += above
        elif kind in (3, 4):
            row, up = rows[y].tolist(), above.tolist()
            for i in range(w * 4):
                a, b, c = (row[i - 4], up[i], up[i - 4]) if i >= 4 else (0, up[i], 0)
                if kind == 3:
                    guess = (a + b) // 2
                else:
                    guess = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2]
                row[i] = (row[i] + guess) & 255
            rows[y] = row
    return rows.reshape(h, w, 4)


# ---------------------------------------------------------------------------------------------------------
# The record

Texture = collections.namedtuple("Texture", "flags word value frames width height format levels")


def parse(d, r):
    """A vcTexture record's payload, or None when it does not read to exactly the record's end.

    frames: None for a texture with pixels; else a list of ("new", offset of the frame's record),
    ("ref", object number) or ("none",). levels: (offset, byte_size) of each level's data."""
    if r.version != 7 or r.end - r.payload < 28:
        return None
    flags, word, count, value = struct.unpack_from("<IIIf", d, r.payload)
    p = r.payload + 16
    frames = []
    for _ in range(count):
        if p + 8 > r.end:
            return None
        present, index = struct.unpack_from("<Ii", d, p)
        if present == 0:
            frames.append(("none",))
            p += 4
        elif index >= 0:
            frames.append(("ref", index))
            p += 8
        else:
            child = vc2.record_at(d, p, r.end)
            if child is None or child.cls != 1:
                return None
            frames.append(("new", p))
            p = child.end
    if p + 12 > r.end or d[p:p + 4] != b"VC \x1a":
        return None
    version, q, end = vc2.chunk(d, p)
    if version != 1 or end != r.end:
        return None
    if count:
        return Texture(flags, word, value, frames, 0, 0, None, []) if q == end else None
    if q + 16 > end:
        return None
    width, height, mips, fmt = struct.unpack_from("<IIII", d, q)
    if fmt not in FORMATS or not 0 < mips <= 16:
        return None
    q += 16
    levels = []
    for i in range(mips):
        if q + 4 > end:
            return None
        size, = struct.unpack_from("<I", d, q)
        if size != level_bytes(FORMATS[fmt], *level_size(width, height, i)):
            return None
        levels.append((q + 4, size))
        q += 4 + size
    return Texture(flags, word, value, None, width, height, FORMATS[fmt], levels) if q == end else None


def level_size(width, height, level):
    return max(1, width >> level), max(1, height >> level)


def level_bytes(fmt, w, h):
    if fmt in BLOCK_BYTES:
        return ((w + 3) // 4) * ((h + 3) // 4) * BLOCK_BYTES[fmt]
    return w * h * 4


# ---------------------------------------------------------------------------------------------------------
# The 32-bit formats: swizzled B, G, R, A

_morton = {}


def morton(w, h):
    """The offset (in pixels) of every pixel of a swizzled w x h surface, as an array [y, x]."""
    if (w, h) not in _morton:
        xs, ys = np.zeros(w, np.uint32), np.zeros(h, np.uint32)
        bit = 0
        for i in range(max(w, h).bit_length()):
            if (1 << i) < w:
                xs |= ((np.arange(w, dtype=np.uint32) >> i) & 1) << bit
                bit += 1
            if (1 << i) < h:
                ys |= ((np.arange(h, dtype=np.uint32) >> i) & 1) << bit
                bit += 1
        _morton[w, h] = ys[:, None] | xs[None, :]
    return _morton[w, h]


def decode_32(data, w, h, fmt):
    pixels = np.frombuffer(data, np.uint8).reshape(w * h, 4)[morton(w, h)][..., [2, 1, 0, 3]]
    if fmt == "X8R8G8B8":
        if pixels[..., 3].any():
            raise ValueError("an X8R8G8B8 texture whose unused byte is not 0")
        pixels[..., 3] = 255
    return pixels


def encode_32(image, fmt):
    h, w = image.shape[:2]
    pixels = image[..., [2, 1, 0, 3]]
    if fmt == "X8R8G8B8":
        pixels[..., 3] = 0
    out = np.empty((w * h, 4), np.uint8)
    out[morton(w, h)] = pixels
    return out.tobytes()


# ---------------------------------------------------------------------------------------------------------
# DXT: the decode

def to_blocks(image):
    """An image as its 4x4 blocks, [block, pixel 0..15, RGBA]; a side that is no multiple of 4 is
    filled with its edge's pixels."""
    h, w = image.shape[:2]
    if w % 4 or h % 4:
        image = np.pad(image, ((0, -h % 4), (0, -w % 4), (0, 0)), mode="edge")
        h, w = image.shape[:2]
    return image.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4)


def from_blocks(blocks, w, h):
    bw, bh = (w + 3) // 4, (h + 3) // 4
    image = blocks.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(image[:h, :w])


def expand_565(c):
    c = c.astype(np.uint16)
    r, g, b = c >> 11, (c >> 5) & 63, c & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1)


def colour_palette(c0, c1, dxt1):
    """The four colours of each block, [block, 0..3, RGBA]. In DXT1 a block with c0 <= c1 has three and
    a transparent black one."""
    e0, e1 = expand_565(c0), expand_565(c1)
    palette = np.full((len(c0), 4, 4), 255, np.uint8)
    palette[:, 0, :3], palette[:, 1, :3] = e0, e1
    palette[:, 2, :3], palette[:, 3, :3] = (2 * e0 + e1) // 3, (e0 + 2 * e1) // 3
    if dxt1:
        three = c0 <= c1
        palette[three, 2, :3] = ((e0 + e1) // 2)[three]
        palette[three, 3] = 0
    return palette


def alpha_palette(a0, a1):
    """DXT5's eight alphas of each block, [block, 0..7]: six between the two when a0 > a1, else four
    between, 0 and 255."""
    a0, a1 = a0.astype(np.uint16), a1.astype(np.uint16)
    palette = np.empty((len(a0), 8), np.uint8)
    palette[:, 0], palette[:, 1] = a0, a1
    for i in range(1, 7):
        palette[:, i + 1] = ((7 - i) * a0 + i * a1) // 7
    four = a0 <= a1
    for i in range(1, 5):
        palette[four, i + 1] = (((5 - i) * a0 + i * a1) // 5)[four]
    palette[four, 6], palette[four, 7] = 0, 255
    return palette


def decode_dxt(data, w, h, fmt):
    size = BLOCK_BYTES[fmt]
    raw = np.frombuffer(data, np.uint8).reshape(-1, size)
    n = len(raw)
    colour = np.ascontiguousarray(raw[:, size - 8:])
    c = colour[:, :4].copy().view("<u2")
    bits = colour[:, 4:].copy().view("<u4")
    index = (bits >> (2 * np.arange(16, dtype=np.uint32))[None, :]) & 3
    blocks = colour_palette(c[:, 0], c[:, 1], fmt == "DXT1")[np.arange(n)[:, None], index]
    if fmt == "DXT3":
        nibbles = np.stack([raw[:, :8] & 15, raw[:, :8] >> 4], -1).reshape(n, 16)
        blocks[..., 3] = nibbles * 17
    elif fmt == "DXT5":
        bits = np.zeros((n, 8), np.uint8)
        bits[:, :6] = raw[:, 2:8]
        bits = bits.view("<u8")
        index = (bits >> (3 * np.arange(16, dtype=np.uint64))[None, :]) & np.uint64(7)
        blocks[..., 3] = alpha_palette(raw[:, 0], raw[:, 1])[np.arange(n)[:, None], index.astype(np.intp)]
    return from_blocks(blocks, w, h)


# ---------------------------------------------------------------------------------------------------------
# DXT: the encode of an image that came out of a decode

def _match(wanted, palette):
    """Each pixel's place in its block's palette: (index [block, 16], True for a block whose 16 pixels
    are all there)."""
    equal = wanted[:, :, None] == palette[:, None, :]
    return equal.argmax(2), equal.any(2).all(1)


def _ramps(bits, three):
    """What each place of a block's colours holds in one channel, for every pair of endpoints of that
    many bits: [place][x0, x1]."""
    key = (bits, three)
    if key not in _ramps.made:
        x = np.arange(1 << bits)
        e = (x << 3) | (x >> 2) if bits == 5 else (x << 2) | (x >> 4)
        e0, e1 = e[:, None], e[None, :]
        _ramps.made[key] = [e0 + 0 * e1, (e0 + e1) // 2, e1 + 0 * e0] if three else \
            [e0 + 0 * e1, (2 * e0 + e1) // 3, (e0 + 2 * e1) // 3, e1 + 0 * e0]
    return _ramps.made[key]


_ramps.made = {}
_channel_memo = {}
_SUBSETS = {(places, k): list(itertools.combinations(range(places), k)) for places in (3, 4) for k in range(1, 5)}


def _channel(bits, three, places, values):
    """The endpoints (x0, x1) of one channel that put `values` at `places`, or None. Of several, the
    two nearest each other, as the game's blocks of one colour have them; then one with x0 > x1."""
    key = (bits, three, places, values)
    if key not in _channel_memo:
        ramps = _ramps(bits, three)
        fits = ramps[places[0]] == values[0]
        for place, value in zip(places[1:], values[1:]):
            fits = fits & (ramps[place] == value)
        found = np.argwhere(fits)
        if not len(found):
            _channel_memo[key] = None
        else:
            best = np.lexsort((found[:, 0] < found[:, 1], np.abs(found[:, 0] - found[:, 1])))[0]
            _channel_memo[key] = (int(found[best, 0]), int(found[best, 1]))
    return _channel_memo[key]


_search_memo = {}


def search_endpoints(colours, dxt1, clear):
    """The endpoints (c0, c1) of a block whose colours (ascending r, g, b numbers) are not both there
    among its pixels: every way of placing them, in their order, along the block's three or four
    colours is tried, each channel by itself. None when no pair of endpoints gives them."""
    key = (colours, dxt1, clear)
    if key in _search_memo:
        return _search_memo[key]
    answer = None
    for three in ([True] if clear else [False, True] if dxt1 else [False]):
        for places in _SUBSETS[3 if three else 4, len(colours)] if len(colours) <= (3 if three else 4) else []:
            r = _channel(5, three, places, tuple(c >> 16 for c in colours))
            g = r and _channel(6, three, places, tuple((c >> 8) & 255 for c in colours))
            b = g and _channel(5, three, places, tuple(c & 255 for c in colours))
            if not b:
                continue
            c0 = r[0] << 11 | g[0] << 5 | b[0]
            c1 = r[1] << 11 | g[1] << 5 | b[1]
            if dxt1 and three != (c0 <= c1):
                if c0 == c1:
                    continue
                c0, c1 = c1, c0        # the same colours: the places between mirror
            elif not dxt1 and c0 < c1:
                c0, c1 = c1, c0        # nine in ten of the game's blocks have c0 > c1
            answer = (c0, c1)
            break
        if answer:
            break
    _search_memo[key] = answer
    return answer


def encode_colour(blocks, dxt1):
    """The colour part of each block, 8 bytes, and True for the blocks whose pixels it decodes to.

    The colours of a block lie in order between its endpoints, so when both endpoints are among the
    pixels they are the highest and the lowest; a block that lacks one goes to `search_endpoints`."""
    n = len(blocks)
    rgb = blocks[..., :3].astype(np.uint32)
    number = rgb[..., 0] << 16 | rgb[..., 1] << 8 | rgb[..., 2]
    clear = blocks[..., 3] == 0 if dxt1 else np.zeros((n, 16), bool)
    high = np.where(clear, 0, number).max(1)
    low = np.where(clear, 0xFFFFFF, number).min(1)
    low[clear.all(1)] = 0
    wanted = blocks.copy()
    if not dxt1:
        wanted[..., 3] = 255
    wanted = wanted.view("<u4")[..., 0]

    def as_565(v):
        return ((v >> 19) << 11 | ((v >> 10) & 63) << 5 | (v >> 3) & 31).astype(np.uint16)

    c0, c1 = as_565(high), as_565(low)
    index, good = _match(wanted, colour_palette(c0, c1, dxt1).view("<u4")[..., 0])
    if dxt1 and not good.all():               # three colours and the transparent one: c0 <= c1
        rows = np.flatnonzero(~good)
        index2, good2 = _match(wanted[rows], colour_palette(c1[rows], c0[rows], True).view("<u4")[..., 0])
        rows, index2 = rows[good2], index2[good2]
        c0[rows], c1[rows] = c1[rows], c0[rows]
        index[rows], good[rows] = index2, True
    if not good.all():                        # an endpoint that no pixel has
        rows = np.flatnonzero(~good)
        ordered = np.sort(np.where(clear[rows], 0xFFFFFFFF, number[rows]), axis=1)
        first = np.ones(ordered.shape, bool)
        first[:, 1:] = ordered[:, 1:] != ordered[:, :-1]
        first &= ordered != 0xFFFFFFFF
        place = np.cumsum(first, axis=1) - 1
        sets = np.full((len(rows), 6), 0xFFFFFFFF, np.uint32)   # up to 4 colours, a 5th: too many
        at = np.nonzero(first)
        sets[at[0], np.minimum(place[at], 4)] = ordered[at]
        sets[:, 5] = clear[rows].any(1)
        distinct, which = np.unique(sets, axis=0, return_inverse=True)
        which = which.reshape(-1)
        found0, found1 = np.zeros(len(distinct), np.uint16), np.zeros(len(distinct), np.uint16)
        for i, row in enumerate(distinct.tolist()):
            colours = tuple(v for v in row[:5] if v != 0xFFFFFFFF)
            ends = search_endpoints(colours, dxt1, bool(row[5])) if 0 < len(colours) <= 4 else None
            if ends:
                found0[i], found1[i] = ends
        c0[rows], c1[rows] = found0[which], found1[which]
        index[rows], good[rows] = _match(wanted[rows], colour_palette(c0[rows], c1[rows], dxt1).view("<u4")[..., 0])
    # A block of one colour that 565 holds: the game's has it as c0 with c1 the next number, never
    # twice; white as c1, with c0 0. Either way the pixels decode the same.
    rows = np.flatnonzero(good & (c0 == c1))
    if len(rows):
        white = c0[rows] == 0xFFFF
        c0[rows], c1[rows] = np.where(white, 0, c0[rows]), np.where(white, 0xFFFF, c0[rows] + (~white))
        index[rows], good[rows] = _match(wanted[rows], colour_palette(c0[rows], c1[rows], dxt1).view("<u4")[..., 0])
    bits = (index.astype(np.uint32) << (2 * np.arange(16, dtype=np.uint32))[None, :]).sum(1, dtype=np.uint32)
    out = np.empty((n, 8), np.uint8)
    out[:, 0:2] = c0.astype("<u2").view(np.uint8).reshape(n, 2)
    out[:, 2:4] = c1.astype("<u2").view(np.uint8).reshape(n, 2)
    out[:, 4:8] = bits.astype("<u4").view(np.uint8).reshape(n, 4)
    return out, good


_alpha_memo = {}


def search_alphas(values):
    """The pair (a0, a1) whose eight alphas hold all of `values`, of the 65,536; None when none does."""
    if values not in _alpha_memo:
        if search_alphas.table is None:
            a0, a1 = np.divmod(np.arange(65536), 256)
            search_alphas.table = alpha_palette(a0, a1)
        fits = np.ones(65536, bool)
        for value in values:
            fits &= (search_alphas.table == value).any(1)
        found = np.flatnonzero(fits)
        _alpha_memo[values] = divmod(int(found[0]), 256) if len(found) else None
    return _alpha_memo[values]


search_alphas.table = None


def encode_alpha(alpha):
    """DXT5's alpha part of each block, 8 bytes, from its 16 alphas, and True for the blocks whose
    alphas it decodes to. The two alphas are the highest and the lowest when the block has both (in the
    four-between form, of the ones that are not its 0 or its 255), else `search_alphas` finds them.
    A block with a 0 or a 255 is tried in the four-between form first, as the game's mostly are."""
    n = len(alpha)
    a0, a1 = alpha.max(1), alpha.min(1)
    index, good = _match(alpha, alpha_palette(a0, a1))
    edge = ((alpha == 0) | (alpha == 255)).any(1)
    six_between = good & edge
    good &= ~edge
    for skip_0, skip_255 in ((True, True), (False, True), (True, False)):
        rows = np.flatnonzero(~good)
        part = alpha[rows]
        skip = (skip_0 & (part == 0)) | (skip_255 & (part == 255))
        low = np.where(skip, 255, part).min(1)
        high = np.where(skip, 0, part).max(1)
        nothing = skip.all(1)                  # only 0 and 255: the highest stands for both ends
        low[nothing] = high[nothing] = part[nothing].max(1)
        index2, good2 = _match(part, alpha_palette(low, high))
        rows = rows[good2]
        a0[rows], a1[rows], index[rows], good[rows] = low[good2], high[good2], index2[good2], True
    rows = np.flatnonzero(~good & six_between)
    a0[rows], a1[rows] = alpha[rows].max(1), alpha[rows].min(1)
    index[rows], good[rows] = _match(alpha[rows], alpha_palette(a0[rows], a1[rows]))
    if not good.all():
        rows = np.flatnonzero(~good)
        distinct, which = np.unique(np.sort(alpha[rows], axis=1), axis=0, return_inverse=True)
        which = which.reshape(-1)
        found = np.zeros((len(distinct), 2), np.uint8)
        for i, row in enumerate(distinct.tolist()):
            ends = search_alphas(tuple(sorted(set(row))))
            if ends:
                found[i] = ends
        a0[rows], a1[rows] = found[which, 0], found[which, 1]
        index[rows], good[rows] = _match(alpha[rows], alpha_palette(a0[rows], a1[rows]))
    # One alpha: the game's block has it as a0 with a1 the next number; 255 as a1, with a0 254.
    rows = np.flatnonzero(good & (a0 == a1))
    if len(rows):
        full = a0[rows] == 255
        a0[rows], a1[rows] = np.where(full, 254, a0[rows]), np.where(full, 255, a0[rows] + (~full))
        index[rows], good[rows] = _match(alpha[rows], alpha_palette(a0[rows], a1[rows]))
    bits = (index.astype(np.uint64) << (3 * np.arange(16, dtype=np.uint64))[None, :]).sum(1, dtype=np.uint64)
    out = np.empty((n, 8), np.uint8)
    out[:, 0], out[:, 1] = a0, a1
    out[:, 2:8] = bits.astype("<u8").view(np.uint8).reshape(n, 8)[:, :6]
    return out, good


def encode_dxt(image, fmt):
    """An image as DXT blocks: (the bytes, True when every block decodes to the image's pixels)."""
    blocks = to_blocks(image)
    colour, good = encode_colour(blocks, fmt == "DXT1")
    if fmt == "DXT1":
        return colour.tobytes(), bool(good.all())
    alpha = np.ascontiguousarray(blocks[..., 3])
    if fmt == "DXT3":
        nibbles = alpha >> 4
        first = (nibbles[:, 0::2] | nibbles[:, 1::2] << 4).astype(np.uint8)
        good &= (nibbles * 17 == alpha).all(1)
    else:
        first, good_alpha = encode_alpha(alpha)
        good &= good_alpha
    return np.concatenate([first, colour], axis=1).tobytes(), bool(good.all())


# ---------------------------------------------------------------------------------------------------------
# The extraction

def decode_level(data, w, h, fmt):
    return decode_dxt(data, w, h, fmt) if fmt in BLOCK_BYTES else decode_32(data, w, h, fmt)


def mips_layout(width, height, mips):
    """Where each level from 1 on lies in <name>.mips.png: [(x, w, h)], and the picture's size."""
    places, x = [], 0
    for level in range(1, mips):
        w, h = level_size(width, height, level)
        places.append((x, w, h))
        x += w
    return places, (x, level_size(width, height, 1)[1])


def mips_path(path):
    return path[:-4] + ".mips.png"


def text(value):
    return "%.9g" % value


def extract():
    index = vc2.Index("textures")
    lines, header_lines, seen = [], [], set()
    count = collections.Counter()
    for container, path in vc2.game_files():
        d = open(path, "rb").read()
        everything = list(vc2.records(d))
        parsed = {r.at: parse(d, r) for r in everything if r.cls == 1}
        rejected = {at for at, t in parsed.items() if t is None}
        count["headers that are not a texture's record"] += len(rejected)
        numbered = [r for r in everything if r.at not in rejected]
        placed, first_line = {}, len(index.lines)
        animations = []
        for r in numbered:
            if r.cls != 1:
                continue
            t = parsed[r.at]
            count["records"] += 1
            header_lines.append("record\t%s\t0x%X\t%s\t%08X" % (container, r.at, r.words.hex(), r.stamp))
            if t.frames is not None:
                animations.append(r)
                continue
            count[t.format] += 1
            raw = struct.pack("<IIfIII", t.flags, t.word, t.value, t.width, t.height,
                              FORMAT_NUMBER[t.format]) + b"".join(d[at - 4:at + size] for at, size in t.levels)
            rel, new = index.place(container, r, raw, ".png")
            placed[r.at] = rel
            if not new:
                continue
            lines.append("%s\t%s\t%d\t%d\t%d\t0x%X\t%d\t%s" % (rel, t.format, t.width, t.height,
                                                               len(t.levels), t.flags, t.word, text(t.value)))
            images = [decode_level(d[at:at + size], *level_size(t.width, t.height, i), t.format)
                      for i, (at, size) in enumerate(t.levels)]
            png_write(index.path(rel), images[0])
            count["files written"] += 1
            if len(images) > 1:
                places, size = mips_layout(t.width, t.height, len(images))
                sheet = np.zeros((size[1], size[0], 4), np.uint8)
                for (x, w, h), image in zip(places, images[1:]):
                    sheet[:h, x:x + w] = image
                png_write(index.path(mips_path(rel)), sheet)
                count["files written"] += 1
        # The animations after their frames, the innermost first: their lines name the frames' files.
        for r in reversed(animations):
            t = parsed[r.at]
            frames = []
            for frame in t.frames:
                if frame[0] == "none":
                    frames.append("-")
                elif frame[0] == "new":
                    frames.append(placed[frame[1]])
                else:
                    target = numbered[frame[1]] if frame[1] < len(numbered) else None
                    if target is None or target.at not in placed:
                        raise ValueError("%s: %s has a frame that is no texture of the file" % (container, r.name))
                    frames.append("%s@%d" % (placed[target.at], frame[1]))
            line = "frames\t%d\t0x%X\t%d\t%s\t%s" % (len(frames), t.flags, t.word, text(t.value), "\t".join(frames))
            rel, new = index.place(container, r, line.encode(), "")
            placed[r.at] = rel
            count["animations"] += 1
            if new:
                lines.append("%s\t%s" % (rel, line))
                count["distinct animations"] += 1
        index.lines[first_line:] = sorted(index.lines[first_line:], key=lambda line: line[1])
    index.save()
    with open(os.path.join(index.root, "textures.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(TEXT_HEADER + "\n".join(lines + header_lines) + "\n")
    count["distinct textures with pixels"] = len(lines) - count["distinct animations"]
    for key in sorted(count):
        print("%-42s %d" % (key, count[key]))


# ---------------------------------------------------------------------------------------------------------
# The check: every record rebuilt from assets/textures alone

class Extracted:
    """What assets/textures holds, and the records it gives back."""

    def __init__(self):
        self.root = os.path.join(vc2.ASSETS, "textures")
        self.info, self.headers, self.index = {}, {}, {}
        with open(os.path.join(self.root, "textures.txt"), encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if line.startswith("#") or not line.strip():
                    continue
                if c[0] == "record":
                    self.headers[c[1], int(c[2], 16)] = (bytes.fromhex(c[3]), int(c[4], 16))
                else:
                    self.info[c[0]] = c[1:]
        self.lines = vc2.Index.load("textures")
        for container, at, name, rel in self.lines:
            self.index[container, at] = (name, rel)
        self.encoded = {}
        self.blocks = collections.Counter()

    def picture(self, rel):
        return png_read(os.path.join(self.root, *rel.split("/")))

    def levels(self, rel):
        """A texture's levels from its PNG files: [(the level's bytes, its picture when it is DXT)],
        and True when every DXT level decodes back to its picture."""
        if rel not in self.encoded:
            fmt, width, height, mips = self.info[rel][0], *map(int, self.info[rel][1:4])
            images = [self.picture(rel)]
            if images[0].shape[:2] != (height, width):
                raise ValueError("%s is not %d x %d" % (rel, width, height))
            if mips > 1:
                sheet = self.picture(mips_path(rel))
                images += [np.ascontiguousarray(sheet[:h, x:x + w])
                           for x, w, h in mips_layout(width, height, mips)[0]]
            out, good = [], True
            for image in images:
                if fmt in BLOCK_BYTES:
                    data, fits = encode_dxt(image, fmt)
                    h, w = image.shape[:2]
                    good &= fits and np.array_equal(decode_dxt(data, w, h, fmt), image)
                    out.append((data, image))
                else:
                    out.append((encode_32(image.copy(), fmt), None))
            self.encoded[rel] = (out, good)
        return self.encoded[rel]

    def record(self, container, at, spans):
        """The bytes of the record at an offset of a file. spans gets (offset in the file, length, file,
        level) of each DXT level: the bytes that an encode cannot promise."""
        name, rel = self.index[container, at]
        words, stamp = self.headers[container, at]
        head = struct.pack("<IiIIH", 1, -1, 1, 0, len(name) + 1) + name.encode("ascii") + b"\0" + words
        head += b"\0" * (-(at + len(head)) % 4)
        start = at + len(head) + 12
        body = self.payload(container, start, rel, spans)
        return head + struct.pack("<III", stamp, 7, start + len(body)) + body

    def payload(self, container, start, rel, spans):
        info = self.info[rel]
        if info[0] == "frames":
            out = struct.pack("<IIIf", int(info[2], 16), int(info[3]), int(info[1]), float(info[4]))
            for frame in info[5:]:
                if frame == "-":
                    out += struct.pack("<I", 0)
                elif "@" in frame:
                    out += struct.pack("<Ii", 1, int(frame.rsplit("@", 1)[1]))
                else:
                    if self.index.get((container, start + len(out)), (None, None))[1] != frame:
                        raise ValueError("the frame %s is not the record that follows" % frame)
                    out += self.record(container, start + len(out), spans)
            return out + struct.pack("<4sII", b"VC \x1a", 1, start + len(out) + 12)
        fmt, width, height, mips = info[0], *map(int, info[1:4])
        levels, good = self.levels(rel)
        out = struct.pack("<IIIf", int(info[4], 16), int(info[5]), 0, float(info[6]))
        data = struct.pack("<IIII", width, height, mips, FORMAT_NUMBER[fmt])
        for i, (level, image) in enumerate(levels):
            data += struct.pack("<I", len(level))
            if image is not None:
                spans.append((start + len(out) + 12 + len(data), len(level), rel, i))
            data += level
        return out + struct.pack("<4sII", b"VC \x1a", 1, start + len(out) + 12 + len(data)) + data


def check():
    e = Extracted()
    count = collections.Counter()
    decoded, counted, failures = {}, set(), []
    files = dict(vc2.game_files())
    d, loaded = None, None
    for container, at, name, rel in e.lines:
        if loaded != container:
            d, loaded = open(files[container], "rb").read(), container
        count["records"] += 1
        spans = []
        try:
            mine = e.record(container, at, spans)
        except Exception as error:
            failures.append("%s 0x%X %s: %s" % (container, at, name, error))
            continue
        game = d[at:at + len(mine)]
        if mine == game:
            count["byte-identical records"] += 1
            identical = True
        else:
            # Outside the DXT levels every byte is to be the game's; inside, the game's blocks are to
            # decode to the PNG's pixels, as the encoded ones do.
            identical = False
            mine_out, game_out = bytearray(mine), bytearray(game)
            good = True
            for offset, size, file, level in spans:
                a, b = offset - at, offset - at + size
                key = (file, level, hashlib.sha1(game[a:b]).digest())
                if key not in decoded:
                    fmt, width, height = e.info[file][0], int(e.info[file][1]), int(e.info[file][2])
                    w, h = level_size(width, height, level)
                    image = e.levels(file)[0][level][1]
                    decoded[key] = len(game[a:b]) == size and np.array_equal(decode_dxt(game[a:b], w, h, fmt), image)
                good &= decoded[key] and e.levels(file)[1]
                mine_out[a:b] = game_out[a:b] = b"\0" * size
            if good and mine_out == game_out:
                count["pixel-identical records"] += 1
            else:
                failures.append("%s 0x%X %s: the rebuilt record is not the game's" % (container, at, name))
        for offset, size, file, level in spans:
            if (file, level) not in counted:
                counted.add((file, level))
                block = BLOCK_BYTES[e.info[file][0]]
                a = np.frombuffer(mine[offset - at:offset - at + size], np.uint8).reshape(-1, block)
                b = np.frombuffer(d[offset:offset + size], np.uint8).reshape(-1, block)
                count["DXT blocks"] += len(a)
                count["DXT blocks as the game's bytes"] += int((a == b).all(1).sum())
                if block == 16:
                    count["DXT3/DXT5 blocks"] += len(a)
                    count["DXT3/DXT5 alpha parts as the game's bytes"] += int((a[:, :8] == b[:, :8]).all(1).sum())
                count["colour parts as the game's bytes"] += int((a[:, -8:] == b[:, -8:]).all(1).sum())
    count["failures"] = len(failures)
    count["extracted files"] = sum(1 for info in e.info.values() if info[0] != "frames") + \
        sum(1 for info in e.info.values() if info[0] != "frames" and int(info[3]) > 1)
    for key in ("records", "extracted files", "byte-identical records", "pixel-identical records", "DXT blocks",
                "DXT blocks as the game's bytes", "colour parts as the game's bytes", "DXT3/DXT5 blocks",
                "DXT3/DXT5 alpha parts as the game's bytes", "failures"):
        print("%-44s %d" % (key, count[key]))
    for failure in failures[:40]:
        print("FAILED", failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv[1:] else extract())
