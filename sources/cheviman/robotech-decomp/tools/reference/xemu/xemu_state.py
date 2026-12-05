"""
Name:        xemu_state.py
Description: the game's state read from the original's memory on xemu, set against the port's by its time
Version:     0.1.0
Created:     01-12-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

The port records its state at each picture (src/state_record.c), what src/state_layout.h lists. xemu knows
nothing of that: it records the console's RAM (XEMU_REFERENCE_MEMORY, xemu-reference.c has the file), as
the game calls its present and before that does anything, which is where the port records. This reads the
same state from it, with the same rows (record_state.layout()), so that a change of the rows needs no
change in xemu. Addresses are the game's own, turned into physical ones by the page tables in the recorded
RAM itself; one with no page, or whose page is not RAM, is an error.

Everything the port's recorder checks is checked here too: addresses, counts, pools, rings that come back
early or do not close, handles and sizes. What does not add up is an error that refuses the recording, never
a list that is left empty. A recording cut short, changed, or with a present missing, is refused too.

**The two are matched by the session and the game's time (vcGameTime), never by the picture's number**: the
session goes up each time that time is lower than at the picture before. A time often has several pictures,
and drawing them changes a little of the state: the first one of each time is taken, on both sides (xemu
records its memory only at those). No time is moved to match another. A time that only one side has fails
the comparison. What was not compared is never a pass:

- **time 0 is not one moment, and is not compared** (r2-registro, 01-12-2026): it has the game's start, and
  in each later session a whole level's load, 177 pictures or more with several states, and its first picture
  is from before the level is loaded. How far the load is does not follow from the time
- nor are the times whose memory xemu did not record (one in so many is)

With all that was compared the same, and some of those, it ends with 3 instead of 0, and says how many.

Other times can have several states too: the HUD's drawing clears what is gone of Entity.incoming_missiles
and incoming_since. They are compared, a difference in them fails like any other, and no field is left out;
but how many of the times compared have more than one state in the port's recording is told, with the
fields that change, GameLoopTickFraction apart (it changes with each picture). xemu's own cannot be known,
since its memory is recorded at the first picture alone.

Whole numbers, bits and handles have to be the same. A float has to be too, unless its field has a margin
(--margins FILE, {"Section.field": how far}), which is to be measured from repeated runs and tried on other
scenarios (PENDING, (a)). xemu is an emulator: a state the same as its is not proof of a console's.

    py -3 tools/reference/xemu/xemu_state.py MEMORY STATE [--margins FILE]   # xemu's and the port's
    py -3 tools/reference/xemu/xemu_state.py MEMORY MEMORY                   # two runs of xemu: how far apart
    py -3 tools/reference/xemu/xemu_state.py STATE STATE                     # two runs of the port

It exits with 0 when they are the same, or within the margins, at every time; 1 when not, when a time is on
one side only, or when nothing was compared; 2 when one cannot be read; and 3 when all that was compared is
the same, and not everything was.
"""
import argparse
import json
import math
import mmap
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import record_state as rs

MAGIC = b"XRMEM001"
RAM = 0x04000000        # XEMU_REFERENCE_RAM
PAGE = 4096
LOW = 0x10000           # where the XBE starts: nothing of the game's is under it
MOST_ERRORS = 8
NOT_A_MOMENT = {0}              # times that are not one moment, so that they are not compared
FRACTION = "GameLoopTickFraction"     # it is another at each picture, whatever the state
# GameObjectFamilies and what hangs from it (src/state_record.c, "The game's objects")
FAMILIES_VA, FAMILIES, FAMILY_SIZE = 0x002B5D80, 32, 0x218
FAMILY_TYPES, FAMILY_TYPE_COUNT, FAMILY_TYPES_MAX = 0x010, 0x20C, 127
TYPE_SIZE, TYPE_OBJECT_SIZE, TYPE_ENTRIES, TYPE_MADE = 0x44, 0x00, 0x24, 0x28
TYPE_CAPACITY, TYPE_FIRST, TYPE_COUNT, TYPE_SERIAL = 0x2C, 0x32, 0x34, 0x38
ENTRY_SIZE, ENTRY_STATE, ENTRY_NEXT, STATE_NONE = 0x1C, 0x0C, 0x14, 0x7FFF
POOL_MAX, OBJECT_SIZE_MAX = 2048, 0x10000
HANDLE_SERIAL, HANDLE_PLACE = 0x7F800000, 0x007FFFFF


class StateError(Exception):
    """A recording, or a state in it, that cannot be read whole."""


def signed(value):
    return value - (1 << 32) if value >> 31 else value


# ── The console's memory ─────────────────────────────────────────

class Memory:
    """The console's RAM at a present, read by the game's addresses."""

    def __init__(self):
        self.ram = bytearray(RAM)
        self.known = {}         # each page of the game's: where it is in RAM, or None
        self.cr0 = self.cr3 = self.cr4 = 0

    def at(self, cr0, cr3, cr4):
        """What the addresses go by now. Any page may have changed, the tables' too."""
        self.known = {}
        self.cr0, self.cr3, self.cr4 = cr0, cr3, cr4
        if not cr0 >> 31:
            raise StateError("the console's pages are off (CR0 0x%08X)" % cr0)
        if cr4 & 0x20:
            raise StateError("the console's pages are of another kind (CR4 0x%08X)" % cr4)

    def entry(self, physical):
        return struct.unpack_from("<I", self.ram, physical)[0] if physical <= RAM - 4 else 0

    def page(self, va):
        """Where the page of an address is in RAM, or None when there is none, or it is not RAM."""
        number = va // PAGE
        if number not in self.known:
            directory = self.entry((self.cr3 & 0xFFFFF000) + 4 * (va >> 22))
            physical = None
            if directory & 1 and directory & 0x80 and self.cr4 & 0x10:
                # (4 MB: the bits for addresses over 4 GB would put it out of the console's RAM)
                physical = (directory & 0xFFC00000) + (va & 0x003FF000) if not directory & 0x001FE000 else None
            elif directory & 1:
                table = self.entry((directory & 0xFFFFF000) + 4 * (va >> 12 & 0x3FF))
                physical = table & 0xFFFFF000 if table & 1 else None
            self.known[number] = physical if physical is not None and physical <= RAM - PAGE else None
        return self.known[number]

    def readable(self, va, size):
        """Whether so many bytes from an address, words, are the game's."""
        if va < LOW or va & 3 or size < 0 or va + size > 1 << 32:
            return False
        return all(self.page(page * PAGE) is not None for page in range(va // PAGE, (va + max(size, 1) - 1) // PAGE + 1))

    def bytes(self, va, size):
        """The bytes of an address that do not go past its page."""
        page = self.page(va) if 0 <= va < 1 << 32 else None
        if page is None or va % PAGE + size > PAGE:
            raise StateError("there is no memory at 0x%08X" % va)
        return page + va % PAGE

    def word(self, va):
        return struct.unpack_from("<I", self.ram, self.bytes(va, 4))[0]

    def half(self, va):
        return struct.unpack_from("<h", self.ram, self.bytes(va, 2))[0]


# ── A state in it ────────────────────────────────────────────────

class Walk:
    """The state's records in a memory, as src/state_record.c takes them."""

    def __init__(self, memory, layout):
        self.m, self.layout, self.out, self.errors = memory, layout, [], []
        self.objects = [(number, s) for number, s in enumerate(layout.sections) if s.row == "OBJECTS"]
        self.walked = {s.family for _, s in self.objects} - {0}

    def wrong(self, text):
        self.errors.append(text)

    def read(self):
        """[((section, key), words)], in the recorder's order; StateError when something does not add up."""
        try:
            self.values()
            self.families(True)
            for number, section in enumerate(self.layout.sections):
                if section.row == "TABLE":
                    self.table(number, section)
            self.families(False)
        except StateError as error:
            self.wrong(str(error))
        if self.errors:
            raise StateError("%d %s: %s" % (len(self.errors), "places" if len(self.errors) > 1 else "place",
                                            "; ".join(self.errors[:MOST_ERRORS])))
        return self.out

    def values(self):
        words = []
        for name, address, _, count, within in self.layout.sections[rs.VALUES].values:
            there = count
            if within:
                there = signed(self.m.word(within))
                if not 0 <= there <= count:
                    self.wrong("%s: %d in use of %d" % (name, there, count))
                    there = count
            words += [self.m.word(address + 4 * i) if i < there else 0 for i in range(count)]
        self.out.append(((rs.VALUES, 0), words))

    def fields(self, number, key, base):
        section, words = self.layout.sections[number], []
        for field in section.fields:
            asked, at, limit = field.when
            count, size = field.count, 2 if field.kind == "S16" else 4
            if asked in ("WITHIN", "WITHIN16"):
                there = signed(self.m.word(base + at)) if asked == "WITHIN" else self.m.half(base + at)
                count = max(0, min(count, there))
            elif asked == "OVER":
                count = count if signed(self.m.word(base + at)) > limit else 0
            elif asked == "EQUAL":
                count = count if signed(self.m.word(base + at)) == limit else 0
            start = base
            if field.through != rs.DIRECT:
                start = self.m.word(base + field.through)
                if not start:
                    count = 0
                elif not self.m.readable(start, field.offset + size * field.count):
                    self.wrong("%s %X: %s is at 0x%08X" % (section.name, key, field.name,
                                                           start + field.offset & 0xFFFFFFFF))
                    count = 0
            start += field.offset
            for i in range(field.count):
                words.append(0 if i >= count else self.m.half(start + 2 * i) & 0xFFFFFFFF if field.kind == "S16"
                             else self.m.word(start + 4 * i))
        self.out.append(((number, key), words))

    def in_use(self, base, section):
        if section.alive == "NONZERO":
            return self.m.word(base + section.at) != 0
        if section.alive == "NOT_FREE" and self.m.word(base + section.at) == 0xFFFFFFFF:
            return False
        if section.alive not in ("NOT_FREE", "ANY_WORD"):
            raise StateError("%s: what makes a record be there is not known: %s" % (section.name, section.alive))
        return any(self.m.word(base + i) for i in range(0, section.stride, 4))

    def table(self, number, section):
        base, count = section.address, section.count
        if section.how == "POINTED":
            base, count = self.m.word(section.address), self.m.word(section.count)
            if not base:
                return
        if count > RAM // section.stride or not self.m.readable(base, count * section.stride):
            self.wrong("%s: %d records at 0x%08X" % (section.name, count, base))
            return
        for i in range(count):
            if self.in_use(base + i * section.stride, section):
                self.fields(number, i, base + i * section.stride)

    def families(self, census):
        for family in range(FAMILIES):
            va = self.m.word(FAMILIES_VA + 4 * family)
            if not va or (not census and family not in self.walked):
                continue
            types = self.m.word(va + FAMILY_TYPE_COUNT) if self.m.readable(va, FAMILY_SIZE) else FAMILY_TYPES_MAX + 1
            if types > FAMILY_TYPES_MAX:
                if census:
                    self.wrong("family %d is at 0x%08X, with too many types or outside the memory" % (family, va))
                continue
            for kind in range(types):
                of = self.m.word(va + FAMILY_TYPES + 4 * kind)
                if not of:
                    continue
                if not self.m.readable(of, TYPE_SIZE):
                    if census:
                        self.wrong("family %d type %d is at 0x%08X" % (family, kind, of))
                elif census:
                    self.out.append(((rs.CENSUS, family << 8 | kind),
                                     [self.m.word(of + TYPE_SERIAL), self.m.word(of + TYPE_COUNT)]))
                else:
                    self.ring(family, kind, of)

    def ring(self, family, kind, of):
        m, name = self.m, "family %d type %d" % (family, kind)
        size, entries, made = m.word(of + TYPE_OBJECT_SIZE), m.word(of + TYPE_ENTRIES), m.word(of + TYPE_MADE)
        count, first = m.word(of + TYPE_COUNT), m.half(of + TYPE_FIRST)
        stride = size + ENTRY_SIZE
        if not count and first == -1:
            return
        if (not count or count > made or made > m.word(of + TYPE_CAPACITY) or made > POOL_MAX or
                size > OBJECT_SIZE_MAX or size % 4 or not m.readable(entries, made * stride)):
            self.wrong("%s: %d objects from entry %d, of %d made of 0x%X bytes at 0x%08X" % (
                name, signed(count), first, made, size, entries))
            return
        seen, i = set(), first
        for k in range(count):
            if not 0 <= i < made or i in seen:
                self.wrong("%s: entry %d %s after %d of its ring's %d" % (
                    name, i, "comes again" if 0 <= i < made else "is not in its pool", k, count))
                return
            seen.add(i)
            entry = entries + i * stride
            handle = m.word(entry)
            if handle & HANDLE_PLACE != family << 18 | kind << 11 | i:
                self.wrong("%s: entry %d has the handle 0x%08X" % (name, i, handle))
                return
            if handle & HANDLE_SERIAL:
                self.object(family, kind, size, entry, handle)
            i = m.half(entry + ENTRY_NEXT)
        if i != first:
            self.wrong("%s: its ring of %d goes on to entry %d" % (name, count, i))

    def object(self, family, kind, size, entry, handle):
        state = self.m.half(entry + ENTRY_STATE)
        for number, section in self.objects:
            if not section.family:
                self.fields(number, handle, entry)
            elif section.family == family and any(first <= kind <= last for first, last in section.types):
                if size < section.size:
                    self.wrong("%s: an object of family %d type %d has 0x%X bytes" % (section.name, family, kind, size))
                elif not section.state or (state != STATE_NONE and state >= section.state):
                    self.fields(number, handle, entry + ENTRY_SIZE)


# ── The two kinds of recordings ──────────────────────────────────

class Xemu:
    """xemu's recording of the console's RAM, checked whole as it is opened."""

    def __init__(self, path, layout):
        self.path, self.layout, self.firsts_, self.blocks = path, layout, [], []
        with open(path, "rb") as file:
            size = os.fstat(file.fileno()).st_size
            if size < len(MAGIC) + 9:
                raise StateError("%s is not a recording of the memory, or it is cut short" % path)
            self.data = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
        if self.data[:len(MAGIC)] != MAGIC:
            raise StateError("%s is not a recording of the memory" % path)
        crc = 0
        for at in range(0, size - 4, 1 << 24):
            crc = zlib.crc32(self.data[at:min(at + (1 << 24), size - 4)], crc)
        presents, told = struct.unpack_from("<II", self.data, size - 8)
        if crc != told or self.data[size - 9:size - 8] != b"E":
            raise StateError("%s is cut short or changed: it does not end with the CRC-32 of what it has" % path)
        self.index(size - 9, presents)

    def index(self, end, presents):
        at, present, session, last = len(MAGIC), 0, 0, None
        while at < end:
            kind = self.data[at:at + 1]
            if kind == b"T":
                if at + 13 > end:
                    raise StateError("%s: present %d does not fit in it" % (self.path, present))
                number, known, time = struct.unpack_from("<III", self.data, at + 1)
                if number != present:
                    raise StateError("%s: present %d comes where %d should" % (self.path, number, present))
                if known != 1:
                    raise StateError("%s: the game's time could not be read at present %d" % (self.path, present))
                if last is not None and time < last:
                    session += 1
                if time != last:
                    self.firsts_.append((session, time, present))
                last, present, at = time, present + 1, at + 13
            elif kind == b"M":
                if at + 21 > end:
                    raise StateError("%s: a memory does not fit in it" % self.path)
                number, _, _, _, pages = struct.unpack_from("<5I", self.data, at + 1)
                if not self.firsts_ or number != present - 1 or self.firsts_[-1][2] != number or (
                        self.blocks and self.blocks[-1][0] == number):
                    raise StateError("%s: the memory of present %d is not the first of its time, or not once"
                                     % (self.path, number))
                if pages > RAM // PAGE or at + 21 + pages * (4 + PAGE) > end:
                    raise StateError("%s: the memory of present %d does not fit in it" % (self.path, number))
                self.blocks.append((number, at))
                at += 21 + pages * (4 + PAGE)
            else:
                raise StateError("%s has something that is not a present after %d of them" % (self.path, present))
        if at != end or present != presents:
            raise StateError("%s has %d presents, and its run made %d" % (self.path, present, presents))
        if not self.blocks:
            raise StateError("%s has no memory" % self.path)
        self.presents = present

    def times(self):
        """{(session, time): the first picture of it}"""
        return {(session, time): picture for session, time, picture in self.firsts_}

    def several(self):
        """Not known: only the first picture's memory of each time is recorded."""
        return None

    def sampled(self):
        """The times whose memory was recorded."""
        by_picture = {picture: (session, time) for session, time, picture in self.firsts_}
        return {by_picture[number] for number, _ in self.blocks}

    def firsts(self, wanted):
        """((session, time), the picture, {(section, key): words}) of each time of 'wanted' with its memory."""
        memory, by_picture = Memory(), {picture: key for key, picture in self.times().items()}
        for number, at in self.blocks:
            _, cr0, cr3, cr4, pages = struct.unpack_from("<5I", self.data, at + 1)
            before = -1
            for i in range(pages):
                start = at + 21 + i * (4 + PAGE)
                page, = struct.unpack_from("<I", self.data, start)
                if not before < page < RAM // PAGE:
                    raise StateError("%s: present %d has page %d out of order, or out of RAM" % (self.path, number, page))
                before = page
                memory.ram[page * PAGE:(page + 1) * PAGE] = self.data[start + 4:start + 4 + PAGE]
            if by_picture[number] in wanted:
                try:
                    memory.at(cr0, cr3, cr4)
                    records = Walk(memory, self.layout).read()
                except StateError as error:
                    raise StateError("%s: at present %d the state cannot be read: %s" % (self.path, number, error)) from None
                named = dict(records)
                if len(named) != len(records):
                    raise StateError("%s: at present %d a record comes twice" % (self.path, number))
                yield by_picture[number], number, named


class Port:
    """The port's own recording (record_state.py)."""

    def __init__(self, path, layout):
        self.path = path
        self.recording = rs.load(path)
        if self.recording.layout.hash() != layout.hash():
            raise StateError("%s was recorded with other rows (%s) than src/state_layout.h has (%s)" % (
                path, self.recording.layout.hash(), layout.hash()))
        self.layout = layout
        self.firsts_ = {}
        last = None
        for start, _ in self.recording.blocks:
            picture, session, time = struct.unpack_from("<3I", self.recording.data, start)
            if (session, time) != last and (session, time) in self.firsts_:
                raise StateError("%s: session %d comes back to time %d at picture %d" % (path, session, time, picture))
            self.firsts_.setdefault((session, time), picture)
            last = session, time
        if not self.firsts_:
            raise StateError("%s has no pictures" % path)

    def times(self):
        return self.firsts_

    def several(self):
        """{a time with more than one state in its pictures: the fields that change}, but for FRACTION."""
        fraction = None
        place = 0
        for name, _, count in self.layout.sections[rs.VALUES].fields_told():
            if name == FRACTION:
                fraction = place
            place += count
        out, last, records, words = {}, None, None, None
        for state in self.recording.states():
            key, now = (state.session, state.time), list(state.words)
            if fraction is not None and state.records[:1] == [(rs.VALUES, 0)]:
                now[state.starts[0] + fraction] = 0
            if key == last and (state.records != records or now != words):
                out.setdefault(key, set()).update(self.changed(state.records, now, records, words))
            last, records, words = key, list(state.records), now
        return out

    def changed(self, records, words, records_before, words_before):
        """The names of what is not the same between two states."""
        def named(which, values):
            out, at = {}, 0
            for record in which:
                size = self.layout.sizes[record[0]]
                out[record], at = values[at:at + size], at + size
            return out

        now, before = named(records, words), named(records_before, words_before)
        names = {"%s (there or not)" % self.layout.sections[record[0]].name for record in now.keys() ^ before.keys()}
        for record in now.keys() & before.keys():
            if now[record] != before[record]:
                names.update("%s.%s" % (self.layout.sections[record[0]].name, word.split("[")[0]) for (word, _), a, b in
                             zip(self.layout.words[record[0]], now[record], before[record]) if a != b)
        return names

    def sampled(self):
        return set(self.firsts_)

    def firsts(self, wanted):
        for state in self.recording.states():
            key = state.session, state.time
            if key in wanted and self.firsts_[key] == state.picture:
                yield key, state.picture, {record: list(words) for record, words in state.named(self.layout).items()}


def load(path, layout):
    """A recording of either kind."""
    try:
        with open(path, "rb") as file:
            return (Xemu if file.read(len(MAGIC)) == MAGIC else Port)(path, layout)
    except (OSError, ValueError) as error:
        raise StateError(str(error)) from None


# ── Setting one against the other ────────────────────────────────

class Field:
    """What was found of a field of a section, over every time."""

    def __init__(self, kind):
        self.kind, self.compared, self.apart, self.over, self.furthest, self.first = kind, 0, 0, 0, 0.0, None


def apart(kind, one, other):
    """How far apart two words are: 0 when they are the same; and inf when they are not, and are not floats
    with a distance."""
    if one == other:
        return 0.0
    if kind != "F32":
        return math.inf
    a, b = struct.unpack("<ff", struct.pack("<II", one, other))
    if not (math.isfinite(a) and math.isfinite(b)):
        return math.inf
    # (0 and -0 are not the same bits, and are 0 apart: that is a difference with no distance)
    return abs(a - b)


class Result:
    def __init__(self):
        self.fields, self.missing, self.only = {}, {}, {}
        self.times = self.both = self.compared = 0
        self.not_moments = self.not_sampled = 0         # the times both have that are not compared
        self.several = []                               # (a recording's path, {a time compared: fields})
        self.offsets = {}


def compare(one, other, layout, margins):
    """What differs between two recordings, at each time whose state both have. 'margins' has how far each
    float field may be."""
    out, times = Result(), (one.times(), other.times())
    both = set(times[0]) & set(times[1])
    out.both = len(both)
    out.only = {source.path if source.path not in out.only else source.path + " (2)": sorted(set(mine) - both)
                for source, mine in zip((one, other), times)}
    moments = {key for key in both if key[1] not in NOT_A_MOMENT}
    wanted = one.sampled() & other.sampled() & moments
    out.times, out.not_moments = len(wanted), len(both) - len(moments)
    out.not_sampled = len(moments) - len(wanted)
    for source in (one, other):
        found = source.several()
        if found is not None:
            out.several.append((source.path, {key: fields for key, fields in found.items() if key in wanted}))
    for (key, picture, mine), (other_key, other_picture, theirs) in zip(one.firsts(wanted), other.firsts(wanted),
                                                                        strict=True):
        if key != other_key:
            raise StateError("the two come to their times in another order: %s and %s" % (key, other_key))
        out.compared += 1
        out.offsets[picture - other_picture] = out.offsets.get(picture - other_picture, 0) + 1
        for record in mine.keys() ^ theirs.keys():
            section = layout.sections[record[0]].name
            count, first = out.missing.get((section, record in mine), (0, None))
            out.missing[section, record in mine] = count + 1, first or (key, record)
        for record in mine.keys() & theirs.keys():
            section = layout.sections[record[0]].name
            for (name, kind), a, b in zip(layout.words[record[0]], mine[record], theirs[record], strict=True):
                # (an array's margin is of all its words)
                field = "%s.%s" % (section, name.split("[")[0])
                found = out.fields.setdefault(field, Field(kind))
                found.compared += 1
                if a == b:
                    continue
                distance = apart(kind, a, b)
                found.apart += 1
                found.furthest = max(found.furthest, distance)
                allowed = kind == "F32" and field in margins and distance <= margins[field]
                found.over += not allowed
                if found.first is None:
                    found.first = (key, record, name, a, b)
    if out.compared != out.times:
        raise StateError("%d times compared of the %d both have" % (out.compared, out.times))
    return out


def told(out, layout, one, other, margins):
    """What was found, in lines; and the code to end with (the header has them)."""
    lines = ["%d times in both; the state was compared at %d of them" % (out.both, out.compared)]
    if out.not_moments:
        lines.append("NOT COMPARED: time %s, which is not one moment, in %d sessions" % (
            ", ".join(map(str, sorted(NOT_A_MOMENT))), out.not_moments))
    if out.not_sampled:
        lines.append("NOT COMPARED: %d times whose memory was not recorded" % out.not_sampled)
    for path, found in out.several:
        lines.append("%d of the %d times compared have more than one state in %s, but for %s%s" % (
            len(found), out.compared, path, FRACTION, "".join("\n    %d:%d: %s%s" % (
                key[0], key[1], ", ".join(sorted(fields)[:8]), "..." if len(fields) > 8 else "")
                for key, fields in sorted(found.items())[:6]) + ("\n    and %d more" % (len(found) - 6) if len(found) > 6 else "")))
    alone = sum(len(keys) for keys in out.only.values())
    for path, keys in out.only.items():
        if keys:
            lines.append("NOT COMPARED: %d times are only in %s: %s%s" % (
                len(keys), path, ", ".join("%d:%d" % key for key in keys[:6]), "..." if len(keys) > 6 else ""))
    lines.append("the pictures' numbers of one less the other's, at the first of each time (told, not used): " +
                 ", ".join("%+d at %d" % pair for pair in sorted(out.offsets.items(), key=lambda p: -p[1])[:6]))
    for (section, mine), (count, (key, record)) in sorted(out.missing.items()):
        lines.append("%s: %d records are only in %s, the first at %d:%d (%s)" % (
            (section, count, one.path if mine else other.path) + key + (rs.record_text(layout, record),)))
    bad = sum(count for count, _ in out.missing.values())
    for name, field in sorted(out.fields.items(), key=lambda it: (-it[1].over, it[0])):
        if not field.apart:
            continue
        bad += field.over
        key, record, word, a, b = field.first
        lines.append("%s%s: %d of %d apart%s%s; the first at %d:%d, %s, %s: %s and %s" % (
            "" if field.over else "within its margin: ", name, field.apart, field.compared,
            ", %.9g at most" % field.furthest if math.isfinite(field.furthest) else "",
            " (%g allowed, %d over)" % (margins[name], field.over) if name in margins else "",
            key[0], key[1], rs.record_text(layout, record), word, rs.value_text(field.kind, a),
            rs.value_text(field.kind, b)))
    same = sum(not field.apart for field in out.fields.values())
    lines.append("%d fields compared: %d the same, %d apart; %d records on one side only; %d words over what they may be" % (
        len(out.fields), same, len(out.fields) - same, sum(c for c, _ in out.missing.values()),
        sum(f.over for f in out.fields.values())))
    if not out.compared:
        lines.append("NOTHING WAS COMPARED: this is no pass")
    if bad or alone or not out.compared:
        return lines, 1
    if out.not_moments or out.not_sampled:
        lines.append("THE SAME WHERE IT WAS COMPARED, and not all of it was: this is no pass")
        return lines, 3
    return lines, 0


def load_margins(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as file:
        margins = json.load(file)
    if not isinstance(margins, dict) or any(not isinstance(v, (int, float)) or isinstance(v, bool) or
                                            not math.isfinite(v) or v < 0 for v in margins.values()):
        raise StateError("%s is not {\"Section.field\": how far}" % path)
    return margins


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("one", help="xemu's memory, or the port's state")
    ap.add_argument("other", help="the other one")
    ap.add_argument("--margins", help="how far each float field may be")
    args = ap.parse_args()
    try:
        layout, margins = rs.layout(), load_margins(args.margins)
        floats = {"%s.%s" % (section.name, name) for section in layout.sections
                  for name, kind, _ in section.fields_told() if kind == "F32"}
        unknown = sorted(set(margins) - floats)
        if unknown:
            raise StateError("%s: not a float field of the layout" % ", ".join(unknown))
        one, other = load(args.one, layout), load(args.other, layout)
        lines, code = told(compare(one, other, layout, margins), layout, one, other, margins)
    except (StateError, OSError, ValueError) as error:
        print("cannot be compared: %s" % error)
        sys.exit(2)
    print("\n".join(lines))
    sys.exit(code)


if __name__ == "__main__":
    main()
