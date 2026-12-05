"""
Name:        picture_compare.py
Description: how far apart two pictures of the game are, on the whole and in each small part, and where
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

tools/xemu_reference.py sets a frame of the original's (xemu's) against the port's of the same number with
it. A mean of the whole picture hides a fault that is small: a black square of 50 pixels in one of 640 x 480
moves it by less than the edges do. So each picture is measured five ways, all in levels of 0 to 255:

    mean    the mean of the channels' absolute differences over the whole picture (a scenario's `original`)
    area    the same mean, in each area of 32 x 32
    edges   in each area of 16 x 16, what is left once edges may be a pixel off
    lines   the same left, in each straight run of 32 pixels, flat, upright or slanted either way: a thin
            line that is missing is a small part of any area, and all of a run (LINES has what each way is
            allowed, whatever its texture)
    tone   in each area of 64 x 64, how much brighter or darker a channel is in one picture than in the
            other (the mean of its differences with their sign, where edges and noise cancel out), the
            furthest of the three channels

The areas overlap by three quarters of their side, and reach every edge of the picture, so a fault is never
only on the line between two of them; each has a value of its own. **What an area is allowed goes with its
texture** (ALLOWED): the pictures' edges and textures are not sampled alike, and the difference that makes
is larger where there is more of them, so one limit for all would be set by the most textured area and let
by almost anything where the picture is flat. The texture is how much each pixel differs from its
neighbours (the spread of its 3 x 3, the mean of its channels), and an area's is the least of the two
pictures', so that a fault in one of them does not raise what it is allowed. An area over what it is allowed
fails the picture; the one told is the furthest over, or the nearest to, what it is allowed.

ALLOWED and LINES are provisional: they were fitted to pictures of 27 and 28-10-2026, of unknown source, and
have to be fitted again with current runs (build/ronda2/xemu/limits.json has how, split.json the pictures
they were fitted to and the ones kept apart to check them on).

The edges check asks, of each pixel, whether its value is between the least and the most of the 3 x 3 pixels
around its place in the other picture, a channel at a time: an edge a pixel off is, and so is the mean of
two neighbours that xemu's 1280 columns halved to 640 leave on one. How far outside it is is what counts, and
it is asked **both ways**, the furthest of the two kept. Asked of one picture only, a thin line or a small
object that is missing from it would be hidden: each pixel of the background where it was is also around
its place in the other. A thing one pixel off is let by, by design; one that is gone is not. So the check is
never alone: area and tone, which forgive nothing, and the whole picture's mean are asked too.

**What it lets by**, by faults added to copies of 46 of October's pictures (build/ronda2/xemu,
faults_report.txt; the first number of each pair is of the pictures the limits were set with, the second of
the others, which had been looked at once before the lines were added):

- a line a pixel wide, 60 levels from what is around it: 16 pixels long, 98 and 99 of each 100; 64 long, 11
  and 7; 128 long, 4 and 3. At 120 levels: 10 and 6 of each 100 that are 16 long, and none of the longer.
  In the pictures short ones are normal: an antenna or an outline a pixel wide is drawn in xemu's 1280
  columns and not in the port's 640, or the other way round (Welcome to Zen City, Ambush Hills)
- anything moved 1 pixel, by design, and 2 pixels too (a disc 6 or 12 across: none was seen; 4 apart, 93
  to 100 of each 100 were)
- small things that differ little: a square of 4 or 8 pixels 24 levels from what is there, 84 to 100 of
  each 100; one of 4 that is black, white or red, 19 to 89 of each 100

A picture that is not a whole 24-bit BMP as the game's are written raises PictureError: it is never taken
as one that is far, nor as one that is near.

    py -3 tools/picture_compare.py ORIGINAL.bmp PORT.bmp [--image OUT.png]
    py -3 tools/picture_compare.py FOLDER FOLDER [--image OUT.png]      # the frames of two folders

By itself it compares what it is given, whatever made it: it says nothing of where the pictures come from
(xemu_reference.py does). It ends with 1 when a picture is over what it is allowed, is not whole or is in
one folder only. The image has, side by side, the original, the port and the difference four times over,
with a box on each measure's area; with two folders, it is of the pair furthest over, or nearest to, what it
is allowed. It needs numpy.
"""
import argparse
import glob
import os
import struct
import sys
import zlib

import numpy

AREAS = {"area": 32, "edges": 16, "tone": 64}       # the sides of each measure's areas
# what an area is allowed, in levels: min(the cap, the base + the slope x the square root of its texture)
ALLOWED = {"area": (1.76, 2.4113, 17.62), "edges": (5.33, 1.1960, 12.60), "tone": (2.03, 2.1306, 6.79)}
# how long a straight run of pixels is, the ways it can go (rows and columns from one pixel to the next), and
# what the mean of each is allowed: xemu's frames are halved across, so upright edges differ the most
LINE = 32
WAYS = {"flat": (0, 1), "upright": (1, 0), "down": (1, 1), "up": (-1, 1)}
LINES = {"flat": 46.36, "upright": 53.64, "down": 38.18, "up": 38.18}
MEASURES = ("mean", "area", "edges", "lines", "tone")
COLOURS = {"area": (255, 64, 64), "edges": (255, 224, 0), "lines": (64, 255, 96), "tone": (64, 160, 255)}


class PictureError(Exception):
    """A file that is not a whole picture, or two that are not of one size."""


def read(path):
    """A 24-bit BMP of the game's frames, rows from the top: (height, width, 3) bytes, R G B."""
    name = os.path.basename(path)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as error:
        raise PictureError("%s cannot be read (%s)" % (name, error.strerror or error))
    if len(data) < 54 or data[:2] != b"BM":
        raise PictureError("%s is not a BMP" % name)
    offset, header, width, height, planes, bits, packed = struct.unpack_from("<IIiiHHI", data, 10)
    row = (width * 3 + 3) & ~3
    if (offset, header, planes, bits, packed) != (54, 40, 1, 24, 0) or width <= 0 or not height:
        raise PictureError("%s is not a 24-bit BMP as the frames are" % name)
    if len(data) != offset + row * abs(height):
        raise PictureError("%s is %d bytes, and a whole one of %d x %d is %d" % (
            name, len(data), width, abs(height), offset + row * abs(height)))
    rows = numpy.frombuffer(data, numpy.uint8, offset=offset).reshape(abs(height), row)[:, :width * 3]
    picture = rows.reshape(abs(height), width, 3)[:, :, ::-1]
    return (picture[::-1] if height > 0 else picture).copy()


def halved(picture):
    """A picture as the console shows it: each two pixels of a row as one, their mean rounded up (the game
    draws 1280 x 480)."""
    wide = picture.astype(numpy.uint16)
    return ((wide[:, 0::2] + wide[:, 1::2] + 1) // 2).astype(numpy.uint8)


def same_size(original, port):
    """The original, halved when it is as wide as the game draws; PictureError when the sizes differ."""
    if original.shape[0] == port.shape[0] and original.shape[1] == 2 * port.shape[1]:
        original = halved(original)
    if original.shape != port.shape:
        raise PictureError("sizes differ: %d x %d and %d x %d" % (
            original.shape[1], original.shape[0], port.shape[1], port.shape[0]))
    return original


def starts(length, side):
    """Where the areas start along a side of the picture: a quarter of an area apart, and one at its end."""
    side = min(side, length)
    out = list(range(0, length - side + 1, max(1, side // 4)))
    return out if out[-1] == length - side else out + [length - side]


def area_means(values, side):
    """The mean of (height, width) values in each area: (the means, their rows, their columns)."""
    high, wide = min(side, values.shape[0]), min(side, values.shape[1])
    total = numpy.zeros((values.shape[0] + 1, values.shape[1] + 1))
    total[1:, 1:] = values.cumsum(0, dtype=numpy.float64).cumsum(1)
    ys = numpy.array(starts(values.shape[0], side))
    xs = numpy.array(starts(values.shape[1], side))
    sums = (total[numpy.ix_(ys + high, xs + wide)] - total[numpy.ix_(ys, xs + wide)] -
            total[numpy.ix_(ys + high, xs)] + total[numpy.ix_(ys, xs)])
    return sums / (high * wide), ys, xs


def allowed(name, textures):
    """What areas of those textures are allowed in a measure, in levels."""
    base, slope, cap = ALLOWED[name]
    # (a mean out of a running sum can round to just under 0)
    return numpy.minimum(cap, base + slope * numpy.sqrt(numpy.maximum(textures, 0)))


def furthest(name, means, textures, ys, xs, shape):
    """The area furthest over, or nearest to, what it is allowed: (its value, what it is allowed, (x, y,
    width, height))."""
    may = allowed(name, textures)
    y, x = numpy.unravel_index(int((means / may).argmax()), means.shape)
    side = AREAS[name]
    return (float(means[y, x]), float(may[y, x]),
            (int(xs[x]), int(ys[y]), min(side, shape[1]), min(side, shape[0])))


def around(picture, pick):
    """The least or the most (pick) of the 3 x 3 pixels around each, a channel at a time."""
    tall = numpy.pad(picture, ((1, 1), (0, 0), (0, 0)), mode="edge")
    tall = pick(pick(tall[:-2], tall[1:-1]), tall[2:])
    broad = numpy.pad(tall, ((0, 0), (1, 1), (0, 0)), mode="edge")
    return pick(pick(broad[:, :-2], broad[:, 1:-1]), broad[:, 2:])


def outside(picture, other):
    """How far each value is out of those the other picture has around its place (0 when it is not)."""
    low, high = around(other, numpy.minimum), around(other, numpy.maximum)
    return numpy.maximum(numpy.maximum(low - picture, picture - high), 0)


def edges_apart(original, port):
    """What is left of each pixel's difference once edges may be a pixel off, both ways: the mean of its
    channels."""
    a, b = original.astype(numpy.int16), port.astype(numpy.int16)
    return numpy.maximum(outside(a, b), outside(b, a)).mean(2)


def line_means(values, way):
    """The mean of each straight run of LINE pixels that way (WAYS), at the top left corner of the box it
    crosses (one that goes up crosses it from its lowest left corner)."""
    dy, dx = WAYS[way]
    if dy < 0:
        return line_means(values[::-1], "down")[::-1]
    out = numpy.zeros((values.shape[0] - dy * (LINE - 1), values.shape[1] - dx * (LINE - 1)))
    for i in range(LINE):
        out += values[dy * i:dy * i + out.shape[0], dx * i:dx * i + out.shape[1]]
    return out / LINE


def furthest_line(values):
    """The straight run furthest over, or nearest to, what its way is allowed: (its mean, what it is
    allowed, the box it crosses)."""
    best = None
    for way, (dy, dx) in WAYS.items():
        means = line_means(values, way)
        y, x = numpy.unravel_index(int(means.argmax()), means.shape)
        found = (float(means[y, x]), LINES[way], (int(x), int(y), dx * (LINE - 1) + 1, abs(dy) * (LINE - 1) + 1))
        if best is None or found[0] / found[1] > best[0] / best[1]:
            best = found
    return best


def texture(picture):
    """How much each pixel differs from its neighbours: the spread of the 3 x 3 around it, the mean of its
    channels."""
    values = picture.astype(numpy.int16)
    return (around(values, numpy.maximum) - around(values, numpy.minimum)).mean(2)


def measure(original, port, most=None):
    """{each of MEASURES: (its value, what it is allowed, its area (x, y, width, height))}, of two pictures
    read(). 'most' is what the mean is allowed, or None for any."""
    original = same_size(original, port)
    signed = original.astype(numpy.int16) - port.astype(numpy.int16)
    apart = numpy.abs(signed).mean(2)
    shape = height, width = apart.shape
    least = numpy.minimum(texture(original), texture(port))
    out = {"mean": (float(apart.mean()), most, (0, 0, width, height))}
    for name, values in (("area", apart), ("edges", edges_apart(original, port))):
        means, ys, xs = area_means(values, AREAS[name])
        out[name] = furthest(name, means, area_means(least, AREAS[name])[0], ys, xs, shape)
        if name == "edges":
            out["lines"] = furthest_line(values)
    tones = [area_means(signed[:, :, channel], AREAS["tone"]) for channel in range(3)]
    tone = numpy.maximum.reduce([numpy.abs(means) for means, _, _ in tones])
    out["tone"] = furthest("tone", tone, area_means(least, AREAS["tone"])[0], tones[0][1], tones[0][2], shape)
    return out


def over(found):
    """The measures over what they are allowed, the furthest over first."""
    past = [(value / may, name) for name, (value, may, _) in found.items() if may is not None and value > may]
    return [name for _, name in sorted(past, reverse=True)]


def nearest(found):
    """How many times what it is allowed the furthest measure is (1 and under: it is allowed)."""
    return max(value / may for value, may, _ in found.values() if may)


def box(picture, at, colour):
    """Draws a box two pixels wide just round an area."""
    x, y, width, height = at
    left, top = max(x - 2, 0), max(y - 2, 0)
    right, bottom = min(x + width + 2, picture.shape[1]), min(y + height + 2, picture.shape[0])
    picture[top:top + 2, left:right] = picture[bottom - 2:bottom, left:right] = colour
    picture[top:bottom, left:left + 2] = picture[top:bottom, right - 2:right] = colour


def write_png(path, picture):
    """Writes (height, width, 3) bytes as a PNG."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    height, width, _ = picture.shape
    rows = numpy.zeros((height, 1 + width * 3), numpy.uint8)
    rows[:, 1:] = picture.reshape(height, width * 3)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(rows.tobytes(), 6)) + chunk(b"IEND", b""))


def write_image(path, original, port, found):
    """Writes the original, the port and their difference four times over, side by side, each with a box
    on each measure's area (COLOURS)."""
    original = same_size(original, port)
    difference = numpy.abs(original.astype(numpy.int16) - port.astype(numpy.int16))
    panels = [original.copy(), port.copy(), numpy.minimum(difference * 4, 255).astype(numpy.uint8)]
    for panel in panels:
        for name, colour in COLOURS.items():
            box(panel, found[name][2], colour)
    gap = numpy.full((port.shape[0], 4, 3), 255, numpy.uint8)
    write_png(path, numpy.concatenate([panels[0], gap, panels[1], gap, panels[2]], 1))


def told(found):
    """A frame's measures in a line, each with what it is allowed and, but for the mean, where its area
    starts (its left top corner; AREAS has its side)."""
    return "  ".join("%s %.2f%s%s%s" % (
        name, value, "" if may is None else " of %.2f" % may, "" if name == "mean" else " at %d,%d" % at[:2],
        " OVER" if may is not None and value > may else "") for name, (value, may, at) in found.items())


def pairs(original, port):
    """[(a name, the original's path, the port's path)] of two files or two folders of frames."""
    if not os.path.isdir(original):
        return [(os.path.basename(port), original, port)]
    names = sorted({os.path.basename(p) for folder in (original, port)
                    for p in glob.glob(os.path.join(folder, "f*.bmp"))})
    return [(name, os.path.join(original, name), os.path.join(port, name)) for name in names]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("original", help="a frame of the original's, or a folder of them")
    ap.add_argument("port", help="a frame of the port's, or a folder of them")
    ap.add_argument("--image", help="write where they differ to this PNG")
    args = ap.parse_args()
    worst, wrong = None, 0
    for name, original, port in pairs(args.original, args.port):
        try:
            a, b = read(original), read(port)
            found = measure(a, b)
        except PictureError as error:
            print("%s  %s" % (name, error))
            wrong += 1
            continue
        print("%s  %s" % (name, told(found)))
        wrong += bool(over(found))
        if worst is None or nearest(found) > nearest(worst[2]):
            worst = (a, b, found)
    if args.image and worst:
        write_image(args.image, *worst)
    sys.exit(1 if wrong or worst is None else 0)


if __name__ == "__main__":
    main()
