"""
Name:        check_state.py
Description: checks how the game's state is read from xemu's memory and set against the port's
Version:     0.1.0
Created:     01-12-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

xemu_state.py is tried with neither the game nor xemu: a small game of its own, with rows of its own, in a
console's memory whose pages are shuffled (and with tables of pages, as the console has them), written as
xemu writes it; and the same game's state written as the port writes it. Each case has one thing wrong, and
has to fail saying it; with nothing wrong, the two have to be the same.

    py -3 tools/reference/xemu/check_state.py [-v]
"""
import contextlib
import hashlib
import io
import itertools
import os
import random
import struct
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import xemu_state as xs

rs = xs.rs
ROWS = """VALUE(Shots, 0x00200000, S32, 1, 0)
VALUE(Targets, 0x00200010, HANDLE, 3, 0x00200004)
VALUE(GameLoopTickFraction, 0x00200030, F32, 1, 0)
TABLE(Goal, FIXED, 0x00201FF0, 0x10, 4, NOT_FREE, 0x0)
FIELD(number, DIRECT, 0x0, U32, 1, ALWAYS)
FIELD(far, DIRECT, 0x4, F32, 1, OVER(0x0, 5))
TABLE(Tally, POINTED, 0x00200020, 0x8, 0x00200024, NONZERO, 0x4)
FIELD(count, DIRECT, 0x4, S32, 1, ALWAYS)
OBJECTS(Entry, 0, 0x0, 0)
FIELD(state, DIRECT, 0xC, S16, 1, ALWAYS)
OBJECTS(Body, 2, 0x20, 0)
TYPES(1, 2)
FIELD(place, DIRECT, 0x0, F32, 3, ALWAYS)
FIELD(step, DIRECT, 0xC, S16, 2, ALWAYS)
FIELD(aim, 0x10, 0x4, F32, 1, ALWAYS)
FIELD(list, DIRECT, 0x18, U32, 2, WITHIN16(0x14))
"""
LAYOUT = rs.Layout(ROWS)
FAMILY, KIND, POOL, TALLIES, AIMS = 0x00300000, 0x00301000, 0x80400FF0, 0x00302000, 0x00303000
BODY = 0x20
failed = passed = 0
made = itertools.count()


def bits(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


class Console:
    """A console's RAM by the game's addresses, its pages shuffled; the one at 0x80400000 is a page of 4 MB."""

    def __init__(self, seed=1):
        self.r, self.words, self.where = random.Random(seed), {}, {}
        self.free = list(range(2048, 15000))
        self.r.shuffle(self.free)
        self.directory, self.tables, self.unmapped = self.free.pop(), {}, set()
        self.big = 0x01000000 >> 22 << 22

    def w(self, va, value):
        self.words[va] = value & 0xFFFFFFFF

    def h(self, va, value):
        word, shift = va & ~3, 8 * (va & 2)
        self.w(word, self.words.get(word, 0) & ~(0xFFFF << shift) | (value & 0xFFFF) << shift)

    def ram(self, also=()):
        """The whole RAM, with its tables."""
        ram = bytearray(xs.RAM)
        needed = {va & ~0xFFF for va in self.words} | {va & ~0xFFF for va in also} | {
            0x200000, 0x201000, 0x202000, 0x2B5000, 0x23A000}
        for page in sorted(needed - self.unmapped):
            if page >> 22 == POOL >> 22:
                struct.pack_into("<I", ram, (self.directory << 12) + 4 * (page >> 22), self.big | 0xE3)
                continue
            if page not in self.where:
                self.where[page] = self.free.pop()
            if page >> 22 not in self.tables:
                self.tables[page >> 22] = self.free.pop()
            struct.pack_into("<I", ram, (self.directory << 12) + 4 * (page >> 22), self.tables[page >> 22] << 12 | 0x67)
            struct.pack_into("<I", ram, (self.tables[page >> 22] << 12) + 4 * (page >> 12 & 0x3FF),
                             self.where[page] << 12 | 0x67)
        for va, value in self.words.items():
            if va & ~0xFFF in self.unmapped:
                continue
            at = self.big + (va & 0x3FFFFF) if va >> 22 == POOL >> 22 else (self.where[va & ~0xFFF] << 12) + (va & 0xFFF)
            struct.pack_into("<I", ram, at, value)
        return ram

    @property
    def controls(self):
        return 0x80010031, self.directory << 12 | 0x18, 0x00000690


def game(step=0):
    """The small game, after so many steps: three bodies of type 1 in a ring, out of order, one destroyed and
    not freed, and one of type 2."""
    c = Console()
    c.w(0x200000, 10 + step)
    c.w(0x200030, bits(0.5))
    c.w(0x200004, 2)
    for i in range(3):
        c.w(0x200010 + 4 * i, 0x90000000 + i)
    for i, (number, far) in enumerate(((3, 1.5), (7, 2.5), (0xFFFFFFFF, 9.0), (0, 0.0))):
        c.w(0x201FF0 + 16 * i, number)
        c.w(0x201FF4 + 16 * i, bits(far))
    c.w(0x200020, TALLIES)
    c.w(0x200024, 3)
    for i, count in enumerate((5, 0, -4)):
        c.w(TALLIES + 8 * i + 4, count)
    c.w(xs.FAMILIES_VA + 8, FAMILY)
    c.w(FAMILY + xs.FAMILY_TYPE_COUNT, 3)
    c.w(FAMILY + 0x214, 0)
    for kind, first, ring in ((1, 2, (2, 0, 3)), (2, 1, (1,))):
        of, pool = KIND + 0x100 * kind, POOL + 0x1000 * kind
        stride = BODY + xs.ENTRY_SIZE
        c.w(FAMILY + xs.FAMILY_TYPES + 4 * kind, of)
        for at, value in ((xs.TYPE_OBJECT_SIZE, BODY), (xs.TYPE_ENTRIES, pool), (xs.TYPE_MADE, 4),
                          (xs.TYPE_CAPACITY, 8), (xs.TYPE_COUNT, len(ring)), (xs.TYPE_SERIAL, 40 + kind)):
            c.w(of + at, value)
        c.h(of + xs.TYPE_FIRST, first)
        c.w(pool + 4 * stride - 4, 0)
        for place, index in enumerate(ring):
            entry, body = pool + index * stride, pool + index * stride + xs.ENTRY_SIZE
            destroyed = kind == 1 and place == 1
            c.w(entry, (0 if destroyed else (0x81 + index) << 23) | 2 << 18 | kind << 11 | index)
            c.h(entry + xs.ENTRY_STATE, -place - 1)
            c.h(entry + xs.ENTRY_NEXT, ring[(place + 1) % len(ring)])
            for i in range(3):
                c.w(body + 4 * i, bits(index + i + step / 4))
            c.h(body + 0xC, -7)
            c.h(body + 0xE, 8)
            c.w(body + 0x10, AIMS + 16 * index if kind == 1 else 0)
            c.w(AIMS + 16 * index + 4, bits(0.25 * index))
            c.h(body + 0x14, 1)
            c.w(body + 0x18, 77)
            c.w(body + 0x1C, 88)
    return c


def expected(step=0):
    """The state of that game, worked out by hand from its rows."""
    f = bits
    out = [((0, 0), [10 + step, 0x90000000, 0x90000001, 0, f(0.5)]), ((1, 0x201), [41, 3]), ((1, 0x202), [42, 1]),
           ((2, 0), [3, 0]), ((2, 1), [7, f(2.5)]), ((3, 0), [5]), ((3, 2), [0xFFFFFFFC])]
    for kind, index, state, aim in ((1, 2, -1, 0.5), (1, 3, -3, 0.75), (2, 1, -1, None)):
        handle = (0x81 + index) << 23 & 0xFFFFFFFF | 2 << 18 | kind << 11 | index
        out.append(((4, handle), [state & 0xFFFFFFFF]))
        out.append(((5, handle), [f(index + i + step / 4) for i in range(3)] + [0xFFFFFFF9, 8] +
                    [f(aim) if aim is not None else 0] + [77, 0]))
    return out


# ── Recordings made up ───────────────────────────────────────────

def xemu_file(path, presents, every=1, spoil=None, change=lambda data: data):
    """xemu's recording of [(the time, the console or None)], as xemu-reference.c writes it. 'spoil' changes
    the pieces, each a kind and its bytes, before the end is worked out; 'change' all the bytes after."""
    path = fresh(path)
    before, last, times, pieces = bytearray(xs.RAM), None, 0, []
    for number, (time, console) in enumerate(presents):
        pieces.append((b"T", struct.pack("<III", number, 1, time)))
        if time != last:
            if times % every == 0:
                ram, out, count = console.ram(), b"", 0
                for page in range(xs.RAM // xs.PAGE):
                    now = ram[page * xs.PAGE:(page + 1) * xs.PAGE]
                    if now != before[page * xs.PAGE:(page + 1) * xs.PAGE]:
                        out, count = out + struct.pack("<I", page) + now, count + 1
                before = ram
                pieces.append((b"M", struct.pack("<5I", number, *console.controls, count) + out))
            times += 1
        last = time
    count = len(presents)
    if spoil:
        pieces, count = spoil(pieces) or pieces, count
    data = xs.MAGIC + b"".join(kind + rest for kind, rest in pieces) + b"E" + struct.pack("<I", count)
    data = change(data + struct.pack("<I", zlib.crc32(data)))
    with open(path, "wb") as f:
        f.write(data)
    return path


def fresh(path):
    """The path, of a file there is not yet: one that is still mapped cannot be written over on Windows."""
    start, extension = os.path.splitext(path)
    return "%s_%d%s" % (start, next(made), extension)


def varint(value):
    out = b""
    while value > 0x7F:
        out, value = out + bytes([value & 0x7F | 0x80]), value >> 7
    return out + bytes([value])


def port_file(path, pictures, rows=ROWS):
    """The port's recording of [(session, time, records)], as state_record.c's header says."""
    path = fresh(path)
    data, before = rs.MAGIC + struct.pack("<I", len(rows)) + rows.encode(), {}
    for number, (session, time, records) in enumerate(pictures):
        block = struct.pack("<III", number, session, time) + varint(0) + varint(1) + varint(len(records))
        words, old = [], []
        for (section, key), record in records:
            block += varint(section) + struct.pack("<I", key)
            words += record
            old += before.get((section, key)) or [0] * len(record)
        places, place = [], 0
        for i, (a, b) in enumerate(zip(words, old)):
            if a != b:
                places.append((i - place, a))
                place = i + 1
        block += varint(len(places)) + b"".join(varint(gap) for gap, _ in places)
        block += struct.pack("<%dI" % len(places), *(value for _, value in places))
        data += b"P" + struct.pack("<I", len(block)) + block
        before = dict(records)
    data += b"E" + struct.pack("<I", len(pictures))
    with open(path, "wb") as f:
        f.write(data + hashlib.md5(data).digest())
    return path


# ── The checks ───────────────────────────────────────────────────

def check(what, good, told=""):
    global passed, failed
    passed, failed = passed + bool(good), failed + (not good)
    if not good or "-v" in sys.argv:
        print("%s  %s%s" % ("ok    " if good else "FAILED", what, "" if good else ": " + str(told)[:500]), flush=True)


def memory_of(console):
    memory = xs.Memory()
    memory.ram = console.ram()
    memory.at(*console.controls)
    return memory


def reads():
    """The state of the small game, word by word, and every fault of its lists."""
    for step in (0, 3):
        found = xs.Walk(memory_of(game(step)), LAYOUT).read()
        check("the small game's state, step %d" % step, found == expected(step), found)

    def fault(what, says, change, unmapped=()):
        c = game()
        change(c)
        c.unmapped.update(unmapped)
        try:
            found = xs.Walk(memory_of(c), LAYOUT).read()
            check(what, False, "it is read: %d records" % len(found))
        except xs.StateError as error:
            check(what, says in str(error), error)

    one, stride = KIND + 0x100, BODY + xs.ENTRY_SIZE
    pool = POOL + 0x1000

    def put(address, value, half=False):
        return lambda c: (c.h if half else c.w)(address, value)

    fault("a ring that comes back early", "comes again after 2", put(pool + xs.ENTRY_NEXT, 2, True))
    fault("a ring that does not close", "goes on to entry", put(one + xs.TYPE_COUNT, 2))
    fault("a ring with more than it has", "comes again after 3", put(one + xs.TYPE_COUNT, 4))
    fault("a next entry out of the pool", "entry 900 is not in its pool", put(pool + 2 * stride + xs.ENTRY_NEXT, 900, True))
    fault("a negative next entry", "entry -2 is not in its pool", put(pool + 2 * stride + xs.ENTRY_NEXT, -2, True))
    fault("a first entry but no count", "0 objects from entry 2", put(one + xs.TYPE_COUNT, 0))
    fault("a count but no first entry", "entry -1 is not in its pool", put(one + xs.TYPE_FIRST, -1, True))
    fault("a negative count", "family 2 type 1: -1 objects", put(one + xs.TYPE_COUNT, -1))
    fault("more made than there is room for", "family 2 type 1", put(one + xs.TYPE_MADE, 9))
    fault("more made than a handle can tell", "family 2 type 1", lambda c: (
        c.w(one + xs.TYPE_MADE, 3000), c.w(one + xs.TYPE_CAPACITY, 3000)))
    fault("a pool that is nowhere", "at 0x00000000", put(one + xs.TYPE_ENTRIES, 0))
    fault("a pool under the game", "at 0x00008000", put(one + xs.TYPE_ENTRIES, 0x8000))
    fault("a pool not at a word", "family 2 type 1", put(one + xs.TYPE_ENTRIES, pool + 2))
    fault("a pool that goes past a page there is not", "at 0x00303FA0", put(one + xs.TYPE_ENTRIES, 0x00303FA0))
    fault("a huge object", "0x7FFFFFFC bytes", put(one, 0x7FFFFFFC))
    fault("an object whose size is not of words", "family 2 type 1", put(one, 0x21))
    fault("an object smaller than its rows", "Body: an object of family 2 type 2 has 0x10 bytes", lambda c: (
        c.w(KIND + 0x200, 0x10), c.w(POOL + 0x2000 + 0x10 + xs.ENTRY_SIZE, c.words[POOL + 0x2000 + stride]),
        c.h(POOL + 0x2000 + 0x10 + xs.ENTRY_SIZE + xs.ENTRY_NEXT, 1)))
    fault("a handle of another type", "entry 2 has the handle", put(pool + 2 * stride, 0x81 << 23 | 2 << 18 | 2 << 11 | 2))
    fault("a family that is nowhere", "family 2 is at 0xF0000000", put(xs.FAMILIES_VA + 8, 0xF0000000))
    fault("a family of no rows that is nowhere", "family 9 is at 0x00000004", put(xs.FAMILIES_VA + 36, 4))
    fault("too many types", "family 2 is at", put(FAMILY + xs.FAMILY_TYPE_COUNT, 128))
    fault("a type that is nowhere", "family 2 type 0 is at 0x05000000", put(FAMILY + xs.FAMILY_TYPES, 0x05000000))
    fault("a table that is nowhere", "Tally: 3 records at 0x7F000000", put(0x200020, 0x7F000000))
    fault("a table of too many", "Tally: 1073741824 records", put(0x200024, 0x40000000))
    fault("a pointer of a record to nowhere", "aim is at 0x00000015", put(pool + 2 * stride + xs.ENTRY_SIZE + 0x10, 0x11))
    fault("an array with more in use than it has", "Targets: 4 in use of 3", put(0x200004, 4))
    fault("an array with fewer than none in use", "Targets: -1 in use of 3", put(0x200004, -1))
    fault("a variable whose page is not there", "there is no memory at 0x00200", lambda c: None, [0x200000])
    fault("a table whose second page is not there", "Goal: 4 records at 0x00201FF0", lambda c: None, [0x202000])


def pages():
    """The game's addresses as the console's tables have them."""
    c = game()
    c.w(0x00500FFC, 0x11223344)
    c.w(0x80401234, 0x55667788)
    m = memory_of(c)
    check("a word through the tables", m.word(0x00500FFC) == 0x11223344)
    check("a word in a page of 4 MB", m.word(0x80401234) == 0x55667788 and m.page(0x80401000) == c.big + 0x1000)
    check("a half with its sign", m.half(POOL + 0x1000 + 2 * (BODY + xs.ENTRY_SIZE) + xs.ENTRY_SIZE + 0xC) == -7)
    check("the pages really are shuffled", c.where[0x200000] << 12 != 0x200000)
    for what, va in (("an address with no table", 0x40000000), ("one with a table and no page", 0x00501000),
                     ("the last one", 0xFFFFFFFC), ("a word across two pages", 0x00500FFE)):
        try:
            m.word(va)
            check(what, False, "it is read")
        except xs.StateError as error:
            check(what, "no memory at 0x%08X" % va in str(error), error)
    check("what is readable", m.readable(0x00500000, 4096) and not m.readable(0x00500000, 4097) and
          not m.readable(0x00500002, 4) and not m.readable(0x8000, 4) and not m.readable(0xFFFFFFFC, 8))
    ram = c.ram()
    table = c.tables[0x00500000 >> 22] << 12
    for what, entry in (("a page that is not RAM", 0x04000067), ("a device's page", 0xFD000067), ("a page not there", 0)):
        struct.pack_into("<I", ram, table + 4 * (0x500 & 0x3FF), entry)
        m = xs.Memory()
        m.ram = ram
        m.at(*c.controls)
        check(what + " has nothing", m.page(0x00500000) is None)
    for what, controls in (("pages off", (0x11, 0, 0)), ("pages of another kind", (0x80000011, 0, 0x20))):
        try:
            xs.Memory().at(*controls)
            check(what, False, "they are taken")
        except xs.StateError:
            check(what, True)


def run(one, other, margins=None):
    """What comparing two files comes to: (the exit code, what it says)."""
    out, argv, layout = io.StringIO(), sys.argv, rs.layout
    margin_path = os.path.join(os.path.dirname(one), "margins.json")
    if margins is not None:
        with open(margin_path, "w", encoding="utf-8") as f:
            f.write(margins)
    sys.argv = ["xemu_state.py", one, other] + (["--margins", margin_path] if margins is not None else [])
    rs.layout = lambda: LAYOUT
    try:
        with contextlib.redirect_stdout(out):
            xs.main()
    except SystemExit as end:
        return end.code, out.getvalue()
    finally:
        sys.argv, rs.layout = argv, layout


def compares(folder):
    """Two recordings matched by time, and what is told of each kind of difference."""
    def path(name):
        return os.path.join(folder, name)

    # the port has several pictures of some times, and what xemu has at its second present is another state
    # of it: only the first of each time counts
    console = [(33, game(0)), (33, game(9)), (66, game(1)), (66, game(9)), (99, game(2)), (132, game(3)), (33, game(0)), (66, game(1))]
    port = [(0, 33, expected(0)), (0, 33, expected(7)), (0, 33, expected(8)), (0, 66, expected(1)), (0, 99, expected(2)),
            (0, 132, expected(3)), (0, 132, expected(5)), (1, 33, expected(0)), (1, 66, expected(1))]
    xemu_path, port_path = xemu_file(path("x.mem"), console), port_file(path("p.rec"), port)
    code, told = run(xemu_path, port_path)
    check("the same states are the same", code == 0 and "6 times in both; the state was compared at 6 of them" in told, told)
    check("the times with several states are told", "2 of the 6 times compared have more than one state" in told and
          "0:33: Body.place, Game.Shots" in told and "0:132: Body.place, Game.Shots" in told, told)
    check("the pictures' numbers are told", "told, not used): +0 at 3, -1 at 3" in told, told)
    code, told = run(port_path, xemu_path)
    check("and the other way round", code == 0, told)
    for name, one in (("xemu's", xemu_path), ("the port's", port_path)):
        code, told = run(one, one)
        check("%s against itself" % name, code == 0, told)

    def against(what, code, says, change, margins=None, x=None):
        records = [list((r, list(w)) for r, w in expected(2))]
        change(records[0])
        other = port_file(path("other.rec"), port[:4] + [(0, 99, records[0])] + port[5:])
        got, told = run(x or xemu_path, other, margins)
        check(what, got == code and all(one in told for one in says), "%s %s" % (got, told))

    def word(index, at, value):
        def change(records):
            records[index][1][at] = value
        return change

    body = len(expected(2)) - 1
    moved = bits(1 + 2 / 4 + 0.5)
    against("a whole number that is not the same", 1, ["Game.Shots: 1 of 6 apart; the first at 0:99", "12 and 13"], word(0, 0, 13))
    against("a handle that is not the same", 1, ["Game.Targets: 1 of 18 apart"], word(0, 1, 0x90000009))
    against("a float that is not the same", 1, ["Body.place: 1 of 54 apart, 0.5 at most"], word(body, 0, moved))
    against("a float within its margin", 0, ["within its margin: Body.place: 1 of 54 apart, 0.5 at most (0.5 allowed, 0 over)"],
            word(body, 0, moved), '{"Body.place": 0.5}')
    against("a float over its margin", 1, ["(0.49 allowed, 1 over)"], word(body, 0, moved), '{"Body.place": 0.49}')
    against("another float's margin is not its own", 1, ["Body.place: 1 of 54 apart"], word(body, 0, moved), '{"Body.aim": 9}')
    against("no margin for what is not a number", 1, ["Body.place: 1 of 54 apart"], word(body, 0, 0x7FC00000), '{"Body.place": 1e30}')
    against("a margin for a whole number is refused", 2, ["Game.Shots: not a float field"], word(0, 0, 13), '{"Game.Shots": 5}')
    against("a negative margin is refused", 2, ["cannot be compared"], word(0, 0, 13), '{"Body.place": -1}')
    against("a record only one side has", 1, ["Body: 1 records are only in"], lambda records: records.pop())
    against("a record only the other has", 1, ["Entry: 1 records are only in"],
            lambda records: records.append(((4, 0x12345), [5])))
    against("a Census that is not the same", 1, ["Census.serial: 1 of 12 apart"], word(1, 0, 99))

    for what, presents, pictures, says in (
            ("a time only xemu has", console[:5] + [(110, game(3))] + console[5:], port, "NOT COMPARED: 1 times are only in"),
            ("a time only the port has", console, port[:5] + [(0, 110, expected(3))] + port[5:], "NOT COMPARED: 1 times are only in"),
            ("a session only the port has", console[:6], port, "NOT COMPARED: 2 times are only in"),
            ("no time both have", [(5, game(0))], port, "NOTHING WAS COMPARED")):
        code, told = run(xemu_file(path("x2.mem"), presents), port_file(path("p2.rec"), pictures))
        check(what, code == 1 and says in told, "%s %s" % (code, told))
    # one time in two: 33, 99, and then session 1's 33
    code, told = run(xemu_file(path("half.mem"), console, every=2), port_path)
    check("the memory of one time in two is no pass", code == 3 and "compared at 3 of them" in told and
          "NOT COMPARED: 3 times whose memory was not recorded" in told and "this is no pass" in told, told)
    # time 0 is not compared, whatever it has; and with nothing else there is nothing compared
    for what, at_zero in (("the same", 0), ("another", 6)):
        code, told = run(xemu_file(path("zero.mem"), [(0, game(at_zero))] + console),
                         port_file(path("zero.rec"), [(0, 0, expected(0)), (0, 0, expected(4))] + port))
        check("time 0 with %s state is not compared, and is no pass" % what, code == 3 and
              "7 times in both; the state was compared at 6" in told and "time 0, which is not one moment, in 1 sessions" in told
              and " apart" in told and "0 apart" in told, told)
    code, told = run(xemu_file(path("only.mem"), [(0, game(0))]), port_file(path("only.rec"), [(0, 0, expected(0))]))
    check("time 0 alone is nothing compared", code == 1 and "NOTHING WAS COMPARED" in told, told)
    code, told = run(xemu_file(path("bad.mem"), [(0, game(0))] + console),
                     port_file(path("bad.rec"), [(0, 0, expected(0))] + port[:4] + [(0, 99, expected(4))] + port[5:]))
    check("a difference is told before what was not compared", code == 1 and "Game.Shots: 1 of 6 apart" in told, told)
    # the fraction alone is not another state; with it, anything else is
    def fraction(step, value, shots=None):
        records = [(record, list(words)) for record, words in expected(step)]
        records[0][1][4] = bits(value)
        if shots is not None:
            records[0][1][0] = shots
        return records
    for what, again, states in (("only its fraction", fraction(1, 0.75), 0), ("its fraction and its shots", fraction(1, 0.75, 99), 1)):
        code, told = run(xemu_file(path("f.mem"), [(33, game(1)), (33, game(1))]),
                         port_file(path("f.rec"), [(0, 33, expected(1)), (0, 33, again)]))
        check("a time with %s changed has %d times with several states" % (what, states), code == 0 and
              "%d of the 1 times compared have more than one state" % states in told, told)
    code, told = run(xemu_file(path("g.mem"), [(33, game(1))]), port_file(path("g.rec"), [(0, 33, fraction(1, 0.75))]))
    check("the fraction is compared all the same", code == 1 and "Game.GameLoopTickFraction: 1 of 1 apart" in told, told)
    code, told = run(xemu_path, xemu_path)
    check("xemu's recording tells nothing of several states", code == 0 and "more than one state" not in told, told)
    code, told = run(port_file(path("rows.rec"), port, ROWS.replace("0x00200000, S32", "0x00200000, U32")), xemu_path)
    check("the port's recording with other rows", code == 2 and "was recorded with other rows" in told, told)


def whole(folder):
    """A recording of xemu's that is not whole is refused."""
    console = [(0, game(0)), (0, game(0)), (33, game(1)), (66, game(2))]
    path = os.path.join(folder, "broken.mem")

    def refused(what, says, **how):
        try:
            xs.Xemu(xemu_file(path, console, **how), LAYOUT)
            check(what, False, "it is taken")
        except xs.StateError as error:
            check(what, says in str(error), error)

    def drop(kind, number):
        return lambda pieces: [p for p in pieces if p[0] != kind or struct.unpack_from("<I", p[1])[0] != number]

    xs.Xemu(xemu_file(path, console), LAYOUT)
    check("a whole one is taken", True)
    refused("one cut short", "CRC-32", change=lambda data: data[:-5000])
    refused("one without its end", "CRC-32", change=lambda data: data[:-9])
    refused("an empty one", "not a recording", change=lambda data: b"")
    refused("one byte that changed", "CRC-32", change=lambda data: data[:9000] + bytes([data[9000] ^ 1]) + data[9001:])
    refused("one with more after its end", "CRC-32", change=lambda data: data + b"x")
    refused("another kind of file", "not a recording", change=lambda data: b"RBSTATE1" + data[8:])
    refused("a present that is missing", "present 2 comes where 1 should", spoil=drop(b"T", 1))
    refused("the last present missing", "has 3 presents, and its run made 4", spoil=lambda pieces: [
        p for p in pieces if struct.unpack_from("<I", p[1])[0] != 3])
    refused("a present that comes twice", "present 1 comes where 2 should",
            spoil=lambda pieces: pieces[:3] + [pieces[2]] + pieces[3:])
    refused("a time that could not be read", "could not be read at present 2", spoil=lambda pieces: [
        (k, struct.pack("<III", 2, 0, 0)) if k == b"T" and struct.unpack_from("<I", r)[0] == 2 else (k, r) for k, r in pieces])
    refused("a memory that is not of its time's first", "not the first of its time", spoil=lambda pieces: [
        pieces[0], pieces[2], (b"M", struct.pack("<I", 1) + pieces[1][1][4:])] + pieces[3:])
    refused("a memory that comes twice", "not the first of its time, or not once",
            spoil=lambda pieces: pieces[:2] + [pieces[1]] + pieces[2:])
    refused("something that is not a piece", "something that is not a present", spoil=lambda pieces: pieces + [(b"Z", b"")])
    refused("no memory at all", "has no memory", spoil=lambda pieces: [p for p in pieces if p[0] == b"T"])
    refused("a memory that does not fit", "does not fit", spoil=lambda pieces: pieces[:-1] + [
        (b"M", pieces[-1][1][:16] + struct.pack("<I", 9000) + pieces[-1][1][20:])])
    for what, page in (("a page out of RAM", xs.RAM // xs.PAGE), ("a page out of order", 0)):
        def spoil(pieces, page=page):
            body = bytearray(pieces[-1][1])
            struct.pack_into("<I", body, len(body) - xs.PAGE - 4, page)
            return pieces[:-1] + [(b"M", bytes(body))]
        recording = xs.Xemu(xemu_file(path, console, spoil=spoil), LAYOUT)
        try:
            list(recording.firsts(recording.sampled()))
            check(what, False, "it is taken")
        except xs.StateError as error:
            check(what, "out of order, or out of RAM" in str(error), error)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        pages()
        reads()
        whole(folder)
        compares(folder)
    print("%d checks passed, %d failed" % (passed, failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
