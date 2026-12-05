"""
Name:        check_sets.py
Description: checks that no failed, partial or stale run of xemu's or of the port's is ever compared
Version:     0.1.0
Created:     01-12-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

tools/xemu_reference.py keeps a run as a set only when it is whole, and compares only sets that are whole
and current. This checks it with neither xemu nor the game: the two programs are stand-ins (a program in
Python behind a .cmd file), which write frames and logs as theirs do, and the files a set's record is of are
made up, all in a folder of their own that is made anew each time (build/tests/sets). Each case has one
fault, and passes only when that fault is what is told. With no fault, the same steps have to make both
sets and compare them: a check that refuses everything passes none of it.

    py -3 tools/reference/xemu/check_sets.py                # every case
    py -3 tools/reference/xemu/check_sets.py -v             # and what each said
    py -3 tools/reference/xemu/check_sets.py --only TEXT    # the cases whose name has TEXT
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, TOOLS)
import numpy

import picture_compare
import scenario
import xemu_reference as xr

BASE = os.path.join(xr.REPO, "build", "tests", "sets")
SCENARIO = "script  f2:a,f4:lx=50:3\nframes  4\ndump    2\nmovies  no\noriginal 1.5\n"
EXPECTING = SCENARIO + "expect  f2-f3 0x1E6834 stays\n"

# What both stand-ins are: a frame's picture is a flat grey with a square of its own number. FAULT says what
# this run does wrong, and where
STAND_IN = r'''
import os, struct, sys, time
fault = os.environ.get("CHECK_SETS_FAULT", "")
def picture(path, width, height, shade, old=False):
    row = (width * 3 + 3) & ~3
    line = bytes([shade]) * (width * 3) + bytes(row - width * 3)
    data = b"BM" + struct.pack("<IHHI", 54 + row * height, 0, 0, 54)
    data += struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, row * height, 0, 0, 0, 0) + line * height
    with open(path, "wb") as f:
        f.write(data)
    if old:
        os.utime(path, (time.time() - 3600,) * 2)
def watched(name):
    # what both programs log of the words they are asked to watch; with the fault "expect", one changes
    lines = ["[WATCH] frame 1 %s = 0x00000005" % word for word in os.environ.get(name, "").split(",") if word]
    if fault == "expect":
        lines += [line.replace("frame 1", "frame 2").replace("05", "06") for line in lines]
    return "".join(line + "\n" for line in lines)
def run(prefix, numbers, width, height):
    for n in numbers:
        if fault == "missing" and n == numbers[1]:
            continue
        wide = 100 if fault == "size" and n == numbers[1] else width
        picture("%s%05d.bmp" % (prefix, n), wide, height, 60 + 10 * n, fault == "old" and n == numbers[0])
    if fault == "cut":
        with open("%s%05d.bmp" % (prefix, numbers[1]), "r+b") as f:
            f.truncate(1000)
    if fault == "text":
        with open("%s%05d.bmp" % (prefix, numbers[1]), "wb") as f:
            f.write(b"not a picture")
    if fault == "extra":
        picture("%s%05d.bmp" % (prefix, 1), width, height, 60)
    if fault == "extra name":
        picture(os.path.join(os.path.dirname(prefix), "f00002 (1).bmp"), width, height, 60)
    if fault == "touches a file":
        with open(os.environ["CHECK_SETS_TOUCH"], "ab") as f:
            f.write(os.environ.get("CHECK_SETS_TOUCH_TEXT", "x").encode())
    if fault == "hangs":
        # past the time it is given, and no longer: killing its .cmd leaves it, with its folder open
        time.sleep(8)
'''
XEMU = STAND_IN + r'''
if sys.argv[1:] == ["-reference_format"]:
    print("xemu-reference format: pad script " + os.environ.get("CHECK_SETS_SAYS", "2"))
    sys.exit(int(os.environ.get("CHECK_SETS_SAYS_CODE", "0")))
out, last, every = os.environ["XEMU_REFERENCE_DIR"], int(os.environ["XEMU_REFERENCE_EXIT"]), int(os.environ["XEMU_REFERENCE_DUMP"])
assert "-snapshot" in sys.argv, "xemu was not given -snapshot"
numbers = list(range(0, last + 1, every))
run(os.path.join(out, "f"), numbers, 1280, 480)
if fault != "no log":
    with open(os.path.join(out, "reference.log"), "w") as log:
        for n in numbers:
            if not (fault == "log misses a frame" and n == numbers[1]):
                log.write("frame %d dumped, %d presented\n" % (n, n + 1))
        log.write(watched("XEMU_REFERENCE_WATCH"))
        if fault == "log cannot write":
            log.write("f00002.bmp: cannot write\n")
        if fault == "log early":
            log.write("frame %d flipped, %d presented: leaving\n" % (last - 1, last))
        elif fault != "log does not leave":
            log.write("frame %d flipped, %d presented: leaving; the pad read 9 times\n" % (last, last + 1))
sys.exit({"exit code": 1, "crash": 0xC0000005 - (1 << 32)}.get(fault, 0))
'''
PORT = STAND_IN + r'''
assert not any(name.startswith("ROBOTECH_RECORD_") for name in os.environ), "the port was asked to record"
last, every = int(os.environ["ROBOTECH_EXIT_FRAME"]), int(os.environ["ROBOTECH_D3D11_DUMP_EVERY"])
run(os.environ["ROBOTECH_D3D11_DUMP"], list(range(0, last, every)), 640, 480)
print(watched("ROBOTECH_WATCH"), end="", file=sys.stderr)
if fault != "log does not leave":
    print("[D3D11] frame %d presented: leaving (ROBOTECH_EXIT_FRAME)" % last, file=sys.stderr)
sys.exit({"exit code": 1, "crash": 0xC0000005 - (1 << 32)}.get(fault, 0))
'''


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def stand_in(name, source, mark=None):
    """A program in Python behind a .cmd file: the .cmd is the executable, and has xemu's mark if any."""
    script, cmd = os.path.join(BASE, name + ".py"), os.path.join(BASE, name + ".cmd")
    write(script, source)
    with open(cmd, "w", encoding="ascii", newline="\r\n") as f:
        f.write("@rem %s\n@\"%s\" -B \"%s\" %%*\n@exit /b %%errorlevel%%\n" % (mark or "", sys.executable, script))
    return cmd


def start():
    """Everything made anew, and the tools pointed at it: nothing of the project's is read or written but
    the tools themselves. What an earlier case left has to be gone first: a stand-in that hangs outlives
    its case by some seconds, with its folder open, and would be taken for a fault of the next one."""
    for left in range(60, -1, -1):
        shutil.rmtree(BASE, ignore_errors=True)
        if not os.path.exists(BASE):
            break
        if not left:
            sys.exit("%s cannot be emptied: something has it open" % BASE)
        time.sleep(0.5)
    files = os.path.join(BASE, "files")
    for name in ("mcpx/mcpx_1.0.bin", "bios/bios.bin", "hdd/xbox_hdd.qcow2", "eeprom.bin"):
        write(os.path.join(files, *name.split("/")), "the " + name)
    write(os.path.join(BASE, "game", "default.xbe"), "the XBE")
    write(os.path.join(BASE, "disc.iso"), "the disc")
    write(os.path.join(BASE, "patch"), "the patch\n")
    write(os.path.join(BASE, "scenarios", "one.txt"), SCENARIO)
    xr.FILES, xr.SETS, xr.OLD_RUNS = files, os.path.join(BASE, "compare"), os.path.join(BASE, "old")
    xr.PATCH, xr.CONFIG = os.path.join(BASE, "patch"), CONFIG
    xr.XEMU = stand_in("xemu", XEMU, xr.MARK + "2")
    xr.hooks = lambda: "swap=1,pad=2"
    xr.disc = lambda movies: os.path.join(BASE, "disc.iso")
    xr.time_for_xemu = lambda sc: 5
    scenario.EXE, scenario.SCENARIOS = stand_in("port", PORT), os.path.join(BASE, "scenarios")
    scenario.game_dir = lambda movies: os.path.join(BASE, "game")
    scenario.RUNS = os.path.join(BASE, "the scenarios' own runs")
    for name in ("CHECK_SETS_FAULT", "CHECK_SETS_TOUCH", "CHECK_SETS_TOUCH_TEXT", "CHECK_SETS_SAYS", "CHECK_SETS_SAYS_CODE"):
        os.environ.pop(name, None)


CONFIG = xr.CONFIG


def load():
    return scenario.load(os.path.join(scenario.SCENARIOS, "one.txt"))


def make(side, fault=""):
    """Makes a side's set with a fault: (its folder or None, what is wrong)."""
    os.environ["CHECK_SETS_FAULT"] = fault
    try:
        return xr.make_set(side, "one", load(), 2)
    finally:
        os.environ["CHECK_SETS_FAULT"] = ""


def both():
    folders = {}
    for side in xr.SIDES:
        folders[side], faults = make(side)
        assert folders[side], "%s: %s" % (side, faults)
    return folders


def compared():
    """Compares the sets there are: (whether it passes, what it says)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        passes = xr.compare("one", load(), 2)
    return passes, out.getvalue()


def spoil(folder, frame, change):
    """Changes a kept frame of a set as 'change' does to its path."""
    change(os.path.join(folder, frame))


def grey(path, shade, width):
    picture = numpy.full((480, width, 3), shade, numpy.uint8)
    write_bmp(path, picture)


def write_bmp(path, picture):
    height, width, _ = picture.shape
    row = (width * 3 + 3) & ~3
    rows = numpy.zeros((height, row), numpy.uint8)
    rows[:, :width * 3] = picture[::-1, :, ::-1].reshape(height, width * 3)
    with open(path, "wb") as f:
        f.write(b"BM" + struct.pack("<IHHI", 54 + row * height, 0, 0, 54) +
                struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, row * height, 0, 0, 0, 0) + rows.tobytes())


# ---- the cases: each starts anew, and returns what came of it and what that has to say ----

def run_fault(side, fault, says, **environment):
    """A run with a fault: it makes no set, what it says has to have 'says', and an earlier good set is
    left as it was, still there to be compared."""
    folders = both()
    before = sorted(os.listdir(folders[side]))
    stamps = {name: os.stat(os.path.join(folders[side], name)).st_mtime_ns for name in before}
    os.environ.update(environment)
    folder, faults = make(side, fault)
    told = "; ".join(faults)
    if folder is not None:
        return "it was kept as a set"
    if says not in told:
        return "it says %r" % told
    if xr.newest(side, "one") != folders[side] or before != sorted(os.listdir(folders[side])) or any(
            os.stat(os.path.join(folders[side], name)).st_mtime_ns != at for name, at in stamps.items()):
        return "the good set there was is not as it was"
    if not os.path.isdir(os.path.join(xr.SETS, "failed", side, "one")):
        return "the run that failed was not kept apart"
    if os.path.isdir(os.path.join(xr.SETS, "running", side, "one")) and os.listdir(
            os.path.join(xr.SETS, "running", side, "one")):
        return "something was left in running/"
    return None


def compare_fault(says, change):
    """Two good sets and one change to what there is: comparing them has to fail and say it."""
    folders = both()
    change(folders)
    passes, told = compared()
    return "it passes" if passes else None if says in told else "it says %r" % told


def record_fault(side, says, change):
    def both_then(folders):
        path = os.path.join(folders[side], "set.json")
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        record = change(record)
        with open(path, "w", encoding="utf-8") as f:
            f.write(record if isinstance(record, str) else json.dumps(record))
    return compare_fault(says, both_then)


def without(record, *keys):
    for key in keys[:-1]:
        record[key[0]] = {k: v for k, v in record[key[0]].items() if k != key[1]}
    return {k: v for k, v in record.items() if k != keys[-1]}


def another(path, text="something else"):
    return lambda folders: write(os.path.join(BASE, *path.split("/")), text)


def good_pair():
    """The steps with no fault: both sets are made, compared and pass, and the scenarios' own folder is not
    written; a set that fails later takes no one's place."""
    both()
    passes, told = compared()
    if not passes or "2 frames, all within" not in told:
        return "a good pair does not pass: %r" % told
    if os.path.exists(scenario.RUNS):
        return "the scenarios' own runs were written"
    with open(os.path.join(xr.FILES, "eeprom.bin"), encoding="utf-8") as f:
        if f.read() != "the eeprom.bin":
            return "the user's EEPROM was written"
    for side in xr.SIDES:
        if not xr.current(side, "one", load(), 2):
            return "the %s's good set is not current" % side
    return None


def unknown_source():
    """Frames with no record, as the stored ones: never compared, and said to be of unknown source."""
    folders = both()
    shutil.rmtree(os.path.join(xr.SETS, "original"))
    shutil.copytree(folders["port"], os.path.join(xr.OLD_RUNS, "one"))
    for name in os.listdir(os.path.join(xr.OLD_RUNS, "one")):
        if name == "set.json":
            os.remove(os.path.join(xr.OLD_RUNS, "one", name))
    passes, told = compared()
    return None if not passes and "unknown source" in told else "it says %r (%s)" % (told, passes)


def newer_stale_set():
    """A newer set that is not current is not passed over for an older one that is."""
    folders = both()
    newer = os.path.join(os.path.dirname(folders["port"]), "29991231-235959-000000_1")
    shutil.copytree(folders["port"], newer)
    with open(os.path.join(newer, "set.json"), encoding="utf-8") as f:
        record = json.load(f)
    record["made by"]["port"] = "0" * 64
    write(os.path.join(newer, "set.json"), json.dumps(record))
    passes, told = compared()
    return None if not passes and "not current: port is another one now" in told else "it says %r" % told


def partial_never_newest():
    """A run in running/, or one that failed, is never the one compared."""
    folders = both()
    for kind in ("running", "failed"):
        shutil.copytree(folders["port"], os.path.join(xr.SETS, kind, "port", "one", "29991231-235959-000000_1"))
    passes, _ = compared()
    return None if passes and xr.newest("port", "one") == folders["port"] else "it is taken as the newest"


def small_fault():
    """A small square in one frame, which the mean of the whole picture lets by, fails the comparison, and
    the image of where is written."""
    folders = both()
    path = os.path.join(folders["port"], "f00002.bmp")
    picture = picture_compare.read(path)
    picture[100:112, 300:312] = 250
    write_bmp(path, picture)
    with open(os.path.join(folders["port"], "set.json"), encoding="utf-8") as f:
        record = json.load(f)
    record["pictures"]["f00002.bmp"] = xr.file_hash(path)
    write(os.path.join(folders["port"], "set.json"), json.dumps(record))
    passes, told = compared()
    image = os.path.join(xr.SETS, "one_f00002.png")
    if passes or "f00002" not in told or "OVER" not in told:
        return "it says %r" % told
    if "mean %s" % "0." not in told:
        return "the mean is not what it should be: %r" % told
    return None if os.path.exists(image) else "there is no image"


def line_cases():
    """What picture_compare.py sees of a thin line or a small object that one picture does not have, either
    way round, and of a thing a pixel off, which it lets by: on made-up flat and textured pictures."""
    noise = numpy.random.default_rng(1)
    grounds = {"flat": numpy.full((480, 640, 3), 90, numpy.uint8),
               "textured": noise.integers(80, 100, (480, 640, 3), dtype=numpy.uint8)}

    def line(picture, way, shift=0):
        out = picture.copy()
        for i in range(64):
            row, column = {"flat": (200, 100 + i), "upright": (100 + i, 200), "down": (100 + i, 100 + i),
                           "up": (300 - i, 100 + i)}[way]
            out[row + (shift if way != "upright" else 0), column + (shift if way == "upright" else 0)] = 240
        return out

    for name, ground in grounds.items():
        for way in picture_compare.WAYS:
            with_line = line(ground, way)
            for side, (a, b) in {"the port's": (with_line, ground), "the original's": (ground, with_line)}.items():
                found = picture_compare.measure(a, b)
                if "lines" not in picture_compare.over(found):
                    return "%s: a %s line 64 long that only one has (%s is without it) is not seen" % (name, way, side)
            # (area forgives nothing, so a bright enough one is over there; the two that let edges be a
            # pixel off must not be)
            past = picture_compare.over(picture_compare.measure(with_line, line(ground, way, 1)))
            if "edges" in past or "lines" in past:
                return "%s: a %s line one pixel off is not let by (%s)" % (name, way, past)
            # (a slanted one two rows off still touches where it was, corner to corner)
            further = 3 if way in ("down", "up") else 2
            if "lines" not in picture_compare.over(picture_compare.measure(with_line, line(ground, way, further))):
                return "%s: a %s line %d pixels off is not seen" % (name, way, further)
        for side in (0, 1):
            pictures = [ground.copy(), ground.copy()]
            pictures[side][300:308, 400:408] = 240
            if "edges" not in picture_compare.over(picture_compare.measure(*pictures)):
                return "%s: an object of 8 pixels that only one has is not seen" % name
    return None


def own_texture():
    """A fault's own texture does not raise what it is allowed: in either picture, over flat ground. A
    checkerboard 10 levels either way is 10 away from it, over the 1.76 and 5.33 a flat area has, and
    under what its own texture (20) would let by (12.5 and 10.7)."""
    ground = numpy.full((480, 640, 3), 90, numpy.uint8)
    board = ground.copy()
    rows, columns = numpy.mgrid[160:192, 160:192]
    board[160:192, 160:192] = numpy.where((rows + columns) % 2, 100, 80)[:, :, None]
    for name, pair in {"the port's": (ground, board), "the original's": (board, ground)}.items():
        past = picture_compare.over(picture_compare.measure(*pair))
        if "area" not in past or "edges" not in past:
            return "a checkerboard in %s picture alone is over only %s" % (name, past)
    return None


def edges_of_areas():
    """A square across the corner of four areas of 32 that do not overlap is seen as one in the middle of
    one, and so is one in the picture's last corner."""
    ground = numpy.full((480, 640, 3), 90, numpy.uint8)
    values = {}
    for name, (y, x) in {"middle": (328, 168), "corner of four": (312, 152), "last corner": (464, 624)}.items():
        port = ground.copy()
        port[y:y + 16, x:x + 16] = 130
        found = picture_compare.measure(ground, port)
        values[name] = found["area"][0]
        at = found["area"][2]
        if not (at[0] <= x and at[1] <= y and at[0] + at[2] >= x + 16 and at[1] + at[3] >= y + 16):
            return "%s: the area told (%s) is not where the square is" % (name, at)
    return None if max(values.values()) - min(values.values()) < 1e-6 else "they are not seen alike: %s" % values


def says(answer, code="0"):
    """What script_format makes of a stand-in with the mark 2 that answers that."""
    os.environ.update({"CHECK_SETS_SAYS": answer, "CHECK_SETS_SAYS_CODE": code})
    return xr.script_format(xr.XEMU)


def formats():
    """An executable with no mark is never run to be asked; one with it has to say the same."""
    if says("2") != 2:
        return "the format of one that says 2 is %r" % (says("2"),)
    for answer, code in (("1", "0"), ("2 and 3", "0"), ("2", "1"), ("3", "0")):
        if not isinstance(says(answer, code), str):
            return "one that answers %r and ends with %s is taken as good" % (answer, code)
    ran = os.path.join(BASE, "ran")
    old = stand_in("old", "open(%r, 'w').close()" % ran)
    if xr.script_format(old) != 1:
        return "one with no mark is not taken as the first"
    if os.path.exists(ran):
        return "one with no mark was run to be asked"
    two_marks = stand_in("two", XEMU, xr.MARK + "2 " + xr.MARK + "1")
    if not isinstance(xr.script_format(two_marks), str):
        return "one with two marks is taken as good"
    other = stand_in("other", XEMU, xr.MARK + "9")
    os.environ.update({"CHECK_SETS_SAYS": "9", "CHECK_SETS_SAYS_CODE": "0"})
    return None if isinstance(xr.script_format(other), str) else "a format not known here is taken as good"


def playable():
    """What each executable is let play: the sticks only by one that says it reads them; the other pads,
    milliseconds and no step by none."""
    for script, plays in (("f2:a", {1, 2}), ("f2:p0.a", {2}), ("f2:lx=50", {2}), ("f2:ly=-100+rthumb:5", {2}),
                          ("f2:p1.a", set()), ("f2:p3.lx=5", set()), ("200:a", set()), ("", set()),
                          (",,", set()), ("f2:lx=101", set()), ("f2:lx=", set()), ("f2:jump", set()),
                          (",".join(["f2:a"] * 513), set()), (",".join(["f2:a"] * 512), {1, 2})):
        got = {version for version in (1, 2) if xr.unplayable(script, version) is None}
        if got != plays:
            return "%r is played by %s, and should be by %s" % (script[:40], got, plays)
    # an old one cannot watch the words, so it is not let play what has to be looked at by them
    for expect, plays in (([], {1, 2}), ([{"line": "x"}], {2})):
        got = {version for version in (1, 2) if xr.cannot_play({"expect": expect}, "f2:a", version) is None}
        if got != plays:
            return "with %d expect lines it is played by %s, and should be by %s" % (len(expect), got, plays)
    return None


RUN_FAULTS = [(side, fault, text) for side, fault, text in (
    ("original", "exit code", "exit code 1"), ("original", "crash", "exit code 0xC0000005"),
    ("original", "hangs", "took too long"), ("original", "no log", "wrote no reference.log"),
    ("original", "log does not leave", "does not say it reached frame 4"),
    ("original", "log early", "it left at 3"), ("original", "log misses a frame", "other frames dumped"),
    ("original", "log cannot write", "cannot write"), ("original", "missing", "f00002.bmp is missing"),
    ("original", "extra", "f00001.bmp is not one of the run's frames"),
    ("original", "extra name", "f00002 (1).bmp is not one of the run's frames"),
    ("original", "size", "f00002.bmp is 100 x 480, not 1280 x 480"),
    ("original", "cut", "f00002.bmp is 1000 bytes"), ("original", "text", "f00002.bmp is not a BMP"),
    ("original", "old", "f00000.bmp was there before the run"),
    ("port", "exit code", "exit code 1"), ("port", "crash", "exit code 0xC0000005"),
    ("port", "log does not leave", "it ended before its last frame"), ("port", "missing", "f00002.bmp is missing"),
    ("port", "extra", "f00001.bmp is not one of the run's frames"),
    ("port", "size", "f00002.bmp is 100 x 480, not 640 x 480"), ("port", "cut", "f00002.bmp is 1000 bytes"),
    ("port", "text", "f00002.bmp is not a BMP"), ("port", "old", "f00000.bmp was there before the run"))]
# what a run must not change while it runs: the file, and what its record calls it
TOUCHED = [("original", "files/hdd/xbox_hdd.qcow2", "hdd"), ("original", "files/eeprom.bin", "eeprom"),
           ("original", "xemu.cmd", "xemu"), ("original", "patch", "patch"), ("original", "disc.iso", "disc"),
           ("port", "port.cmd", "port"), ("port", "game/default.xbe", "xbe")]
# what makes a set stale once it is made: the file that changes, and what is told
STALE = [("xemu.cmd", "@rem " + xr.MARK + "2\n@exit /b 0\n", "not current: xemu is another one now"),
         ("patch", "another", "not current: patch is another one now"),
         ("disc.iso", "another disc", "not current: disc is another one now"),
         ("files/mcpx/mcpx_1.0.bin", "another", "not current: mcpx is another one now"),
         ("files/bios/bios.bin", "another", "not current: bios is another one now"),
         ("files/hdd/xbox_hdd.qcow2", "another", "not current: hdd is another one now"),
         ("files/eeprom.bin", "another", "not current: eeprom is another one now"),
         ("port.cmd", "@exit /b 0\n", "not current: port is another one now"),
         ("game/default.xbe", "another", "not current: xbe is another one now"),
         ("scenarios/one.txt", SCENARIO.replace("f2:a", "f2:b"), "not current: script is another one now"),
         ("scenarios/one.txt", SCENARIO + "saves   compare\n", "not current: scenario is another one now"),
         ("scenarios/one.txt", SCENARIO + "fixes   on\n", "not current: scenario is another one now"),
         ("scenarios/one.txt", SCENARIO.replace("dump    2", "dump    1"), "not current: dump is another one now"),
         ("scenarios/one.txt", SCENARIO.replace("frames  4", "frames  6"), "not current: frames is another one now"),
         ("scenarios/one.txt", SCENARIO.replace("movies  no", "movies  yes"), "not current: movies is another")]


# what does not change a run: a set made before it is still current
SAME_RUN = {"a comment": "# a comment\n" + SCENARIO, "its limit": SCENARIO.replace("original 1.5", "original 1.7"),
            "no limit": SCENARIO.replace("original 1.5\n", ""), "a records line": SCENARIO + "records yes\n",
            "an expect line": SCENARIO + "expect  f0-f1 0x1E6834 stays\n",
            "spaces and the order of its lines": "original 1.5\nmovies   no\ndump 2\nframes 4\n\nscript f2:a,f4:lx=50:3\n"}


def same_run(text):
    """A set is still current, and compared, once that is all that changed in its scenario."""
    both()
    write(os.path.join(scenario.SCENARIOS, "one.txt"), text)
    for side in xr.SIDES:
        faults = xr.set_faults(xr.newest(side, "one"), side, "one", load(), 2)
        if faults:
            return "the %s's set is not current: %s" % (side, faults)
    passes, told = compared()
    return None if passes else "it is not compared: %r" % told


def scenario_changed(side, text, says):
    """The scenario's file changes while a side runs. The run goes by what was read before it, and its set is
    of that: it is still current when the run would be the same, and is not compared when it would not."""
    both()
    os.environ.update({"CHECK_SETS_TOUCH": os.path.join(scenario.SCENARIOS, "one.txt"), "CHECK_SETS_TOUCH_TEXT": text})
    folder, faults = make(side, "touches a file")
    if folder is None:
        return "there is no set: %s" % faults
    with open(os.path.join(scenario.SCENARIOS, "one.txt"), encoding="utf-8") as f:
        if not f.read().endswith(text):
            return "the scenario was not changed"
    passes, told = compared()
    if says is None:
        return None if passes else "it is not compared: %r" % told
    return "it passes" if passes else None if says in told else "it says %r" % told


def expecting():
    """A scenario with an expect line both sides meet is compared, and xemu is asked for its words alone."""
    folders = both()
    for asked in (False, True):
        if asked:
            write(os.path.join(scenario.SCENARIOS, "one.txt"), EXPECTING)
            folders = both()
            passes, told = compared()
            if not passes:
                return "it is not compared: %r" % told
        with open(os.path.join(folders["original"], "reference.log"), encoding="utf-8") as f:
            if ("[WATCH] frame 1 0x001E6834 = 0x00000005" in f.read()) != asked:
                return "xemu was %sasked to watch the word" % ("not " if asked else "")
    return None


def unexpected(side):
    """A side that does not do what is expected makes no set, and what it did not do is told."""
    write(os.path.join(scenario.SCENARIOS, "one.txt"), EXPECTING)
    folder, faults = make(side, "expect")
    if folder is not None:
        return "it was kept as a set"
    told = "; ".join(faults)
    says = ["expect f2-f3 0x1E6834 stays: it changed 1 times"] + (["on the original, "] if side == "original" else [])
    return None if all(one in told for one in says) else "it says %r" % told


def made_with_records():
    """With a records line the port is run all the same, and is not asked to record (its stand-in says so)."""
    write(os.path.join(scenario.SCENARIOS, "one.txt"), SCENARIO + "records yes\n")
    folder, faults = make("port")
    return None if folder else "no set: %s" % faults


def run_values():
    """Each thing that changes a run changes the scenario's hash, alone, and nothing else does."""
    base = dict(load(), disk="one_disk")
    top = os.path.join(scenario.SCENARIOS, "one_disk")
    write(os.path.join(top, "UDATA", "save.bin"), "a save")
    first = xr.scenario_hash(base)
    for key, other in (("script", "f2:b"), ("frames", 5), ("dump", 1), ("movies", "yes"), ("saves", "compare"),
                       ("fixes", "on"), ("disk", "")):
        if other == base[key] or xr.scenario_hash(dict(base, **{key: other})) == first:
            return "%s does not change it" % key
    if set(xr.RUN_VALUES) != {"script", "frames", "dump", "movies", "saves", "fixes", "disk"}:
        return "its values are %s" % (xr.RUN_VALUES,)
    for key, other in (("records", "yes"), ("original", "9"), ("expect", [{"line": "x"}]), ("anything", "else")):
        if xr.scenario_hash(dict(base, **{key: other})) != first:
            return "%s changes it" % key
    code = scenario.code_script(600, "AB")[0]
    if xr.scenario_hash(dict(base, script=base["script"] + "," + code)) == first:
        return "the steps of a code do not change it"
    known, scenario.DISK_TIME = scenario.DISK_TIME, scenario.DISK_TIME + 60
    dated = xr.scenario_hash(base)
    without = xr.scenario_hash(dict(base, disk=""))
    scenario.DISK_TIME = known
    if dated == first or without != xr.scenario_hash(dict(base, disk="")):
        return "the date of the disk's files does not count, or counts with no disk"

    def change(what, made, unmade):
        made()
        changed = xr.scenario_hash(base) != first
        unmade()
        if not changed:
            return what + " does not change it"
        return None if xr.scenario_hash(base) == first else what + ": undone, it is not as it was"

    save = os.path.join(top, "UDATA", "save.bin")
    for wrong in (change("a file of the disk changed", lambda: write(save, "b save"), lambda: write(save, "a save")),
                  change("a file more in the disk", lambda: write(os.path.join(top, "x"), ""),
                         lambda: os.remove(os.path.join(top, "x"))),
                  change("a file of the disk with another name", lambda: os.rename(save, save + "2"),
                         lambda: os.rename(save + "2", save)),
                  change("an empty folder more in the disk", lambda: os.mkdir(os.path.join(top, "TDATA")),
                         lambda: os.rmdir(os.path.join(top, "TDATA")))):
        if wrong:
            return wrong
    try:
        xr.scenario_hash(dict(base, disk="not_there"))
        return "a disk that is not there is taken"
    except ValueError:
        return None


def another_rule():
    """A set made by another rule is refused, even if its hash is this rule's: an older one, with the hash
    of the file, has no number."""
    for change in (lambda made: made.pop("scenario rule"), lambda made: made.update({"scenario rule": 1})):
        folders = both()
        path = os.path.join(folders["original"], "set.json")
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        change(record["made by"])
        write(path, json.dumps(record))
        passes, told = compared()
        if passes or "not current: scenario rule is another one now" not in told:
            return "it says %r (%s)" % (told, passes)
        start()
    return None


def cases():
    yield "a good pair", good_pair
    for side, fault, text in RUN_FAULTS:
        yield "the %s's run: %s" % (side, fault), lambda s=side, f=fault, t=text: run_fault(s, f, t)
    for side, path, what in TOUCHED:
        yield "the %s's run changes %s" % (side, path), lambda s=side, p=path, w=what: run_fault(
            s, "touches a file", w + " changed while it ran", CHECK_SETS_TOUCH=os.path.join(BASE, *p.split("/")))
    for path, text, told in STALE:
        yield "%s after the sets: %s" % (path, told[13:]), lambda p=path, t=text, w=told: compare_fault(
            w, another(p, t))
    for side in xr.SIDES:
        width = xr.SIZES[side][0]
        yield "a frame of the %s's set is gone" % side, lambda s=side: compare_fault(
            "f00002.bmp is missing", lambda fs: spoil(fs[s], "f00002.bmp", os.remove))
        yield "a frame of the %s's set is another whole one" % side, lambda s=side, w=width: compare_fault(
            "f00002.bmp is not the one its run wrote",
            lambda fs: spoil(fs[s], "f00002.bmp", lambda p: grey(p, 81, w)))
        yield "a frame of the %s's set is cut short" % side, lambda s=side: compare_fault(
            "f00002.bmp is", lambda fs: spoil(fs[s], "f00002.bmp", lambda p: os.truncate(p, 5000)))
        yield "there is a frame too many in the %s's set" % side, lambda s=side, w=width: compare_fault(
            "f00003.bmp is not one of", lambda fs: grey(os.path.join(fs[s], "f00003.bmp"), 80, w))
        yield "there is no set of the %s's" % side, lambda s=side: compare_fault(
            "there is none", lambda fs: shutil.rmtree(os.path.dirname(fs[s])))
        yield "the %s's set has no record" % side, lambda s=side: compare_fault(
            "unknown source", lambda fs: os.remove(os.path.join(fs[s], "set.json")))
        yield "the %s's record is cut short" % side, lambda s=side: record_fault(
            s, "unknown source", lambda record: json.dumps(record)[:200])
        yield "the %s's record is of another side" % side, lambda s=side: record_fault(
            s, "its record is of", lambda record: dict(record, side="another"))
        yield "the %s's record is of another scenario" % side, lambda s=side: record_fault(
            s, "its record is of", lambda record: dict(record, name="two"))
        yield "the %s's record is of a run that failed" % side, lambda s=side: record_fault(
            s, "a run that failed", lambda record: dict(record, **{"exit code": 1}))
        yield "the %s's record does not say what made it" % side, lambda s=side: record_fault(
            s, "unknown source", lambda record: without(record, "made by"))
        yield "the %s's record misses one of what made it" % side, lambda s=side: record_fault(
            s, "not current: script is another one now", lambda record: dict(record, **{"made by": {
                k: v for k, v in record["made by"].items() if k != "script"}}))
        yield "the %s's record misses a frame" % side, lambda s=side: record_fault(
            s, "its record has other frames", lambda record: dict(record, pictures={
                k: v for k, v in record["pictures"].items() if k != "f00002.bmp"}))
        yield "the %s's frames are older than its run" % side, lambda s=side: compare_fault(
            "was there before the run", lambda fs: spoil(fs[s], "f00000.bmp", lambda p: os.utime(
                p, (time.time() - 3600,) * 2)))
    for what, text in SAME_RUN.items():
        yield "%s in the scenario changes nothing of a set" % what, lambda t=text: same_run(t)
    for side in xr.SIDES:
        yield "a comment put in the scenario while the %s runs" % side, lambda s=side: scenario_changed(
            s, "# a comment\n", None)
        yield "another dump put in the scenario while the %s runs" % side, lambda s=side: scenario_changed(
            s, "dump    1\n", "not current: dump is another one now")
    yield "a scenario with an expect line that both sides meet", expecting
    for side in xr.SIDES:
        yield "the %s does not do what is expected" % side, lambda s=side: unexpected(s)
    yield "a run of the port of a scenario with a records line", made_with_records
    yield "what changes a run, and what does not", run_values
    yield "a set made by another rule", another_rule
    yield "only frames of unknown source", unknown_source
    yield "a newer set that is stale", newer_stale_set
    yield "runs that are not sets", partial_never_newest
    yield "a small fault in one frame", small_fault
    yield "thin lines, small objects and a pixel off", line_cases
    yield "the corners of the areas", edges_of_areas
    yield "a fault's own texture", own_texture
    yield "which scripts an executable says it plays", formats
    yield "which scripts are run on it", playable


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", action="store_true", help="tell each case as it ends")
    ap.add_argument("--only", default="", metavar="TEXT", help="only the cases whose name has TEXT")
    args = ap.parse_args()
    failed = count = 0
    for name, case in cases():
        if args.only not in name:
            continue
        count += 1
        start()
        try:
            wrong = case()
        except Exception as error:      # (any error of a case is a failure of that case)
            wrong = "%s: %s" % (type(error).__name__, error)
        failed += bool(wrong)
        if wrong or args.v:
            print("%s  %s%s" % ("FAILED" if wrong else "ok    ", name, ": " + wrong if wrong else ""), flush=True)
    start()
    shutil.rmtree(BASE, ignore_errors=True)
    print("%d cases, %d failed" % (count, failed))
    sys.exit(1 if failed or not count else 0)


if __name__ == "__main__":
    main()
