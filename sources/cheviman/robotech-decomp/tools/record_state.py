"""
Name:        record_state.py
Description: the game's state at every picture of a run, read whole and compared with a reference
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

The game records its state as each picture is about to be presented (src/state_record.c, which has the
file's format and exactly when it reads it): what src/state_layout.h lists, with the functions of the C
that show what each thing is, and what was left out and why. This module is the other side: it reads a
run's recording, saves it as a reference and compares one with the other, word by word, floats by their
bits. They are the port's own results: a run as its reference shows that nothing recorded changed, and
nothing of how near the port is to the original.

A recording is whole or it is refused (ValueError): one that is missing, cut short, with a byte changed, a
picture missing, repeated or out of order, or one that says something of the game's could not be read.

    py -3.14 tools/record_state.py RUN OTHER_RUN            # two run folders: the first thing that differs
    py -3.14 tools/record_state.py RUN REFERENCE.state
    py -3.14 tools/record_state.py RUN --show 1200          # what the state was at picture 1200
    py -3.14 tools/record_state.py RUN --show 1200 Veritech position    # only what has these words
    py -3.14 tools/record_state.py RUN --count              # how many of each thing the run ever had
    py -3.14 tools/record_state.py --layout                 # the layout's rows, and their hash

It exits with 0 when the two are the same, 1 when they differ and 2 when one cannot be read.

For tools/scenario.py: settings(out, sc) is what turns the recording on for a run in the folder out,
read(out, sc) its recording, compare(record, reference_path) None or the first difference, and
save(record, reference_path) the reference. The same recording always saves the same bytes (with the same
version of Python's lzma; what is compared is what they hold, so another version's bytes do as well).
"""
import argparse
import hashlib
import lzma
import os
import re
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYOUT = os.path.join(REPO, "src", "state_layout.h")
EXTENSION = ".state"
FILE = "state.rec"
MAGIC = b"RBSTATE1"
DIRECT = 0xFFFFFFFF
VALUES, CENSUS = 0, 1       # the two first sections; each TABLE and OBJECTS row is one more
COMMENT = re.compile(r"/\*.*?\*/", re.S)
ROW = re.compile(r"(?m)^(VALUE|TABLE|OBJECTS|TYPES|FIELD)\((.*)\)\s*$")
WHEN = re.compile(r"(ALWAYS|WITHIN|WITHIN16|OVER|EQUAL)(?:\((\w+)(?:, (\w+))?\))?")
MORE = 6                    # how many more differences of the first picture that differs are told


# ── The layout ───────────────────────────────────────────────────

class Field:
    """Some words of a record: where they are, what they are, and when they count."""

    def __init__(self, args):
        self.name, through, offset, self.kind, count, when = args
        self.through = DIRECT if through == "DIRECT" else int(through, 0)
        self.offset, self.count = int(offset, 0), int(count, 0)
        asked, at, number = WHEN.fullmatch(when).groups()
        self.when = (asked, int(at or "0", 0), int(number or "0", 0))


class Section:
    """One kind of record: the variables, the Census, or a TABLE's or OBJECTS' row with its fields."""

    def __init__(self, name, row=None, args=()):
        self.name, self.row, self.types, self.fields = name, row, [], []
        if row == "TABLE":
            self.how, self.alive = args[1], args[5]
            self.address, self.stride, self.count, self.at = (int(args[i], 0) for i in (2, 3, 4, 6))
            self.size = self.stride
        elif row == "OBJECTS":
            self.family, self.size, self.state = (int(args[i], 0) for i in (1, 2, 3))

    def words(self):
        """(name, kind) of each word of one of its records, in order."""
        out = []
        for name, kind, count in self.fields_told():
            out += [("%s[%d]" % (name, i) if count > 1 else name, kind) for i in range(count)]
        return out

    def fields_told(self):
        return [(f.name, f.kind, f.count) for f in self.fields]


class Values(Section):
    """The game's variables, which are one record."""

    def __init__(self):
        super().__init__("Game")
        self.values = []        # (name, address, kind, count, within)

    def fields_told(self):
        return [(name, kind, count) for name, _, kind, count, _ in self.values]


class Layout:
    """The rows of state_layout.h: 'text' as a recording carries them, and the sections they make."""

    def __init__(self, text):
        self.text = text
        census = Section("Census")
        census.fields_told = lambda: [("serial", "U32", 1), ("count", "S32", 1)]
        self.sections = [Values(), census]
        for line in text.splitlines():
            found = ROW.fullmatch(line)
            if not found:
                raise ValueError("the layout has a row that is not one: %s" % line)
            row, args = found.group(1), split(found.group(2))
            if row == "VALUE":
                self.sections[VALUES].values.append((args[0], int(args[1], 0), args[2], int(args[3], 0),
                                                     int(args[4], 0)))
            elif row == "TYPES":
                self.sections[-1].types.append((int(args[0], 0), int(args[1], 0)))
            elif row == "FIELD":
                self.sections[-1].fields.append(Field(args))
            else:
                self.sections.append(Section(args[0], row, args))
        self.words = [section.words() for section in self.sections]
        self.sizes = [len(words) for words in self.words]

    def hash(self):
        return hashlib.md5(self.text.encode()).hexdigest()


def split(args):
    """The arguments of a row: the commas that are not in brackets part them."""
    out, depth = [""], 0
    for char in args:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if char == "," and not depth:
            out.append("")
        else:
            out[-1] += char
    return [arg.strip() for arg in out]


def layout(path=LAYOUT):
    """The layout as state_layout.h has it now."""
    source = COMMENT.sub(" ", open(path, encoding="utf-8").read())
    rows = ["%s(%s)" % (row, re.sub(r"\s+", " ", args).strip()) for row, args in ROW.findall(source)]
    return Layout("".join(row + "\n" for row in rows))


# ── A recording ──────────────────────────────────────────────────

class State:
    """What a picture's record says: its numbers, its records and their words, one after another."""

    def __init__(self, picture, session, time, records, starts, words):
        self.picture, self.session, self.time = picture, session, time
        self.records, self.starts, self.words = records, starts, words

    def named(self, layout_):
        """{(section, key): its words}"""
        return {record: self.words[start:start + layout_.sizes[record[0]]]
                for record, start in zip(self.records, self.starts)}


class Recording:
    """A whole recording, checked as it is made: 'data' its bytes, 'blocks' where each picture's are."""

    def __init__(self, data, where):
        self.data, self.where, self.blocks = data, where, []
        if data[:8] != MAGIC:
            raise ValueError("%s is not a recording of the state" % where)
        if len(data) < 33 or hashlib.md5(data[:-16]).digest() != data[-16:]:
            raise ValueError("%s is cut short or changed: it does not end with the MD5 of what it has" % where)
        end = len(data) - 21        # 'E', how many pictures, the MD5
        size, = struct.unpack_from("<I", data, 8)
        at = 12 + size
        if at > end:
            raise ValueError("%s is cut short: its layout does not fit in it" % where)
        self.layout = Layout(data[12:at].decode())
        while at < end and data[at] == ord("P") and at + 5 <= end:
            size, = struct.unpack_from("<I", data, at + 1)
            if size < 12 or at + 5 + size > end:
                raise ValueError("%s: picture %d does not fit in it" % (where, len(self.blocks)))
            picture, = struct.unpack_from("<I", data, at + 5)
            if picture != len(self.blocks):
                raise ValueError("%s: picture %d comes where %d should: one is missing, repeated or out of order"
                                 % (where, picture, len(self.blocks)))
            self.blocks.append((at + 5, at + 5 + size))
            at += 5 + size
        if at != end or data[at] != ord("E"):
            raise ValueError("%s has something that is not a picture after %d of them" % (where, len(self.blocks)))
        count, = struct.unpack_from("<I", data, at + 1)
        if count != len(self.blocks):
            raise ValueError("%s has %d pictures, and its run presented %d" % (where, len(self.blocks), count))
        self.check_errors()

    def check_errors(self):
        for number, (start, _) in enumerate(self.blocks):
            if self.data[start + 12]:
                count, at = varint(self.data, start + 12)
                size, at = varint(self.data, at)
                raise ValueError("%s: in picture %d the game's state cannot be read (%d %s): %s"
                                 % (self.where, number, count, "places" if count > 1 else "place",
                                    self.data[at:at + size].decode(errors="replace")))

    def states(self):
        """The state at each picture, in order. A state is good until the next one is asked for."""
        sizes, records, starts, words = self.layout.sizes, [], [], []
        for number, (start, end) in enumerate(self.blocks):
            picture, session, time = struct.unpack_from("<3I", self.data, start)
            errors, at = varint(self.data, start + 12)
            changed, at = varint(self.data, at)
            if changed:
                before = {record: words[first:first + sizes[record[0]]] for record, first in zip(records, starts)}
                count, at = varint(self.data, at)
                records, starts, words = [], [], []
                for _ in range(count):
                    section, at = varint(self.data, at)
                    if section >= len(sizes):
                        raise ValueError("%s: picture %d has a record of a section there is not" % (self.where, number))
                    record = (section, struct.unpack_from("<I", self.data, at)[0])
                    at += 4
                    records.append(record)
                    starts.append(len(words))
                    words += before.get(record) or [0] * sizes[section]
            count, at = varint(self.data, at)
            places, place = [], 0
            for _ in range(count):
                gap, at = varint(self.data, at)
                places.append(place + gap)
                place += gap + 1
            if place > len(words) or at + 4 * count != end:
                raise ValueError("%s: picture %d's changes do not fit its records" % (self.where, number))
            for place, value in zip(places, struct.unpack_from("<%dI" % count, self.data, at)):
                words[place] = value
            yield State(picture, session, time, records, starts, words)

    def state(self, picture):
        for state in self.states():
            if state.picture == picture:
                return state
        raise ValueError("%s has no picture %d" % (self.where, picture))


def varint(data, at):
    """(the number at 'at', where it ends)"""
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def load(path):
    """The recording in a file, a run's or a reference."""
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        raise ValueError("there is no recording of the state: %s" % error) from None
    if path.endswith(EXTENSION):
        try:
            data = lzma.decompress(data, format=lzma.FORMAT_XZ)
        except (lzma.LZMAError, EOFError) as error:
            raise ValueError("%s is not a reference, or it is cut short: %s" % (path, error)) from None
    try:
        return Recording(data, path)
    except (IndexError, struct.error, UnicodeDecodeError) as error:
        raise ValueError("%s is not a whole recording: %s" % (path, error)) from None


# ── What is told of a difference ─────────────────────────────────

def type_names():
    """({a family's number: its name}, {(family number, type): its name}), as far as symbols.txt knows them."""
    import json
    try:
        import symbols
        named = symbols.load()["types"]
        with open(os.path.join(REPO, "symbols", "registries.json"), encoding="utf-8") as file:
            families = {family["number"]: family["name"] for family in json.load(file)["families"]}
    except (ImportError, OSError, KeyError, ValueError):
        return {}, {}
    numbers = {name: number for number, name in families.items()}
    return families, {(numbers[family], number): found[0] for (family, number), found in named.items()
                      if family in numbers}


NAMES = []          # type_names()' answer, once something has to be told


def handle_text(handle):
    if not handle:
        return "none"
    if not NAMES:
        NAMES.append(type_names())
    families, types = NAMES[0]
    family, number = handle >> 18 & 0x1F, handle >> 11 & 0x7F
    return "%s %s (handle 0x%08X: family %d, type %d, entry %d, serial %d)" % (
        families.get(family, "family %d" % family), types.get((family, number), "type %d" % number), handle,
        family, number, handle & 0x7FF, handle >> 23 & 0xFF)


def value_text(kind, value):
    if kind == "HANDLE":
        return handle_text(value)
    if kind == "F32":
        return "%.9g (0x%08X)" % (struct.unpack("<f", struct.pack("<I", value))[0], value)
    if kind == "FLAGS":
        return "0x%X" % value
    if kind in ("S32", "S16"):
        return str(value - (1 << 32) if value >> 31 else value)
    return str(value)


def record_text(layout_, record):
    """What a record is of: its section, and its key as what it is."""
    section, key = layout_.sections[record[0]], record[1]
    if record[0] == VALUES:
        return "the game's variables"
    if record[0] == CENSUS:
        if not NAMES:
            NAMES.append(type_names())
        families, types = NAMES[0]
        return "Census of %s %s (family %d, type %d)" % (
            families.get(key >> 8, "family %d" % (key >> 8)), types.get((key >> 8, key & 0xFF), "type %d" % (key & 0xFF)),
            key >> 8, key & 0xFF)
    return "%s %s" % (section.name, handle_text(key) if section.row == "OBJECTS" else "number %d" % key)


def differences(layout_, reference, now):
    """The differences between two states of the same picture, in the order of the records."""
    out = []
    for name, was, is_ in (("session", reference.session, now.session), ("game time", reference.time, now.time)):
        if was != is_:
            out.append("the %s: %d in the reference, %d now" % (name, was, is_))
    if reference.records == now.records and reference.words == now.words:
        return out
    before, after = reference.named(layout_), now.named(layout_)
    both = [record for record in reference.records if record in after]
    for record, start in zip(now.records, now.starts):
        if record not in before:
            out.append("%s: only now" % record_text(layout_, record))
            continue
        for (name, kind), was, is_ in zip(layout_.words[record[0]], before[record], after[record]):
            if was != is_:
                out.append("%s, %s: %s in the reference, %s now" % (
                    record_text(layout_, record), name, value_text(kind, was), value_text(kind, is_)))
    out += ["%s: only in the reference" % record_text(layout_, record)
            for record in reference.records if record not in after]
    if both != [record for record in now.records if record in before]:
        was, is_ = next((a, b) for a, b in zip(both, (r for r in now.records if r in before)) if a != b)
        out.append("the order: %s in the reference where now there is %s" % (
            record_text(layout_, was), record_text(layout_, is_)))
    return out


def first_difference(reference, now):
    """What differs first between two recordings, or None."""
    if reference.layout.text != now.layout.text:
        was, is_ = reference.layout.text.splitlines(), now.layout.text.splitlines()
        row = next((i for i, (a, b) in enumerate(zip(was, is_)) if a != b), min(len(was), len(is_)))
        return ("the state was recorded with another layout (%s in the reference, %s now), so the two cannot be "
                "compared; the first row that differs is %d: %s in the reference, %s now" % (
                    reference.layout.hash()[:8], now.layout.hash()[:8], row + 1,
                    was[row] if row < len(was) else "none", is_[row] if row < len(is_) else "none"))
    if reference.data != now.data:
        # the same bytes up to a picture are the same states up to it, but other bytes can be the same state
        pictures = zip(reference.states(), now.states(), reference.blocks, now.blocks)
        apart = False
        for was, is_, (start, end), (begin, stop) in pictures:
            apart = apart or reference.data[start:end] != now.data[begin:stop]
            if not apart:
                continue
            found = differences(reference.layout, was, is_)
            if found:
                more = found[1:1 + MORE]
                return "state: picture %d (session %d, game time %d): %s%s%s" % (
                    is_.picture, is_.session, is_.time, found[0],
                    "; and in the same picture: " + "; ".join(more) if more else "",
                    "; and %d more" % (len(found) - 1 - MORE) if len(found) > 1 + MORE else "")
    if len(reference.blocks) != len(now.blocks):
        return "state: %d pictures in the reference, %d now" % (len(reference.blocks), len(now.blocks))
    return None


# ── What tools/scenario.py calls ─────────────────────────────────

def settings(out, sc):
    """What turns the recording on, for a run in the folder 'out'."""
    return {"ROBOTECH_RECORD_STATE": os.path.join(out, FILE)}


def read(out, sc):
    """The recording of the run in the folder 'out'; ValueError when it is not whole."""
    record = load(os.path.join(out, FILE))
    if len(record.blocks) != sc["frames"]:
        raise ValueError("%s has %d pictures, and the scenario has %d" % (record.where, len(record.blocks),
                                                                          sc["frames"]))
    return record


def compare(record, reference_path):
    """None when a run's recording is as the reference; if not, what differs first."""
    return first_difference(load(reference_path), record)


def save(record, reference_path):
    """Writes a run's recording as the reference."""
    data = lzma.compress(record.data, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32,
                         filters=[{"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME,
                                   "dict_size": 1 << 26}])
    with open(reference_path, "wb") as file:
        file.write(data)


def show(record, picture, words):
    """Prints the state at a picture: the records' lines that have all the words, in any case."""
    state = record.state(picture)
    print("picture %d, session %d, game time %d, %d records of %d words" % (
        state.picture, state.session, state.time, len(state.records), len(state.words)))
    for found, start in zip(state.records, state.starts):
        told = record_text(record.layout, found)
        for (name, kind), value in zip(record.layout.words[found[0]], state.words[start:]):
            line = "%s, %s: %s" % (told, name, value_text(kind, value))
            if all(word.lower() in line.lower() for word in words):
                print(line)


def count(record):
    """Prints how many records of each section the run ever had, and in how many words they ever changed."""
    seen = [set() for _ in record.layout.sections]
    changed = [set() for _ in record.layout.sections]
    before = {}
    for state in record.states():
        now = state.named(record.layout)
        for found, words in now.items():
            seen[found[0]].add(found[1])
            if found in before and before[found] != words:
                changed[found[0]].update(i for i, (a, b) in enumerate(zip(before[found], words)) if a != b)
        before = now
    for section, keys, words, names in zip(record.layout.sections, seen, changed, record.layout.words):
        still = [name for i, (name, _) in enumerate(names) if i not in words]
        print("%-18s %5d seen, %d of %d words changed%s" % (
            section.name, len(keys), len(words), len(names), "; never: " + " ".join(still) if still and keys else ""))


def find(path):
    """The recording a path on the command line names: a run's folder, its file or a reference."""
    return load(os.path.join(path, FILE) if os.path.isdir(path) else path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="?", help="a run's folder")
    ap.add_argument("other", nargs="?", help="another one, or a reference, to compare it with")
    ap.add_argument("--show", nargs="+", metavar=("PICTURE", "WORD"), help="the state at a picture")
    ap.add_argument("--count", action="store_true", help="how many of each thing the run had")
    ap.add_argument("--layout", action="store_true", help="the layout's rows and their hash")
    args = ap.parse_args()
    try:
        if args.layout:
            now = layout()
            print("%s# %d rows, %s" % (now.text, len(now.text.splitlines()), now.hash()))
        elif args.run and args.show:
            show(find(args.run), int(args.show[0]), args.show[1:])
        elif args.run and args.count:
            count(find(args.run))
        elif args.run and args.other:
            now, reference = find(args.run), find(args.other)
            found = first_difference(reference, now)
            print(found or "the same state at each of the %d pictures" % len(now.blocks))
            sys.exit(1 if found else 0)
        else:
            ap.error("a run, and another one or a reference to compare it with, or --show, --count or --layout")
    except ValueError as error:
        print(error)
        sys.exit(2)


if __name__ == "__main__":
    main()
