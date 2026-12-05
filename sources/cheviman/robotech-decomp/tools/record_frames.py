"""
Name:        record_frames.py
Description: every picture a run presented, by its hash, read whole and compared with a reference
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

The game writes the MD5 of each picture it presents (ROBOTECH_RECORD_PICTURES, src/state_record.c): of the
BMP that ROBOTECH_D3D11_DUMP would write of it, from the same bytes in memory, the frame before the gamma.
So a picture's hash is also its dump's md5sum, and the one a scenario's .frames has for it. This module
reads those hashes, saves them as a reference and compares them. They are the port's own results: pictures
as the reference's show that nothing changed, and nothing of how near they are to the original's.

A recording is whole or it is refused (ValueError): one that is missing, cut short, with a line changed, a
picture missing, repeated or out of order, one that could not be read back from the GPU, or a dump in the
run's folder that is not the picture that was hashed.

    py -3.14 tools/record_frames.py RUN OTHER_RUN           # two run folders: the pictures that differ
    py -3.14 tools/record_frames.py RUN REFERENCE.pictures
    py -3.14 tools/record_frames.py --dump 1234,1300-1305 menu --to FOLDER [--exe EXE [--exe OTHER_EXE]]

The last one gets the pictures themselves: it runs the scenario up to the last of them and leaves them in
FOLDER as BMPs, f01234.bmp. The reference has only hashes, so its pictures come from the build that made
it: with that build's executable as the first --exe and the new one as the second, it runs both, into
FOLDER/1 and FOLDER/2, and says how many pixels differ, by how much at most and in which part of each
picture. It opens the game. Any other run dumps chosen pictures with ROBOTECH_D3D11_DUMP_FRAMES=1234,1300-1305
beside its ROBOTECH_D3D11_DUMP.

Two runs or a run and a reference: it exits with 0 when they are the same, 1 when they differ and 2 when
one cannot be read.

For tools/scenario.py: settings(out, sc) is what turns the recording on for a run in the folder out,
read(out, sc) its recording, compare(record, reference_path) None or the first difference, and
save(record, reference_path) the reference. The same recording always saves the same bytes.

A reference has a line for each stretch of pictures with the same hash, with its first picture and the
first 16 digits of the MD5 (64 bits: enough for a change not to pass, and half the size), and ends as the
recording does:

    robotech picture reference 1
    00000 3f786850e387550f
    00002 89e6c98d92887913
    end 900 <MD5 of all the lines before this one>
"""
import argparse
import glob
import hashlib
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTENSION = ".pictures"
FILE = "pictures.txt"
TITLE = "robotech pictures 1"
REFERENCE_TITLE = "robotech picture reference 1"
KEPT = 16           # the MD5's digits that a reference has


class Recording:
    """The hash of each picture, from the first one; 'where' is the file it comes from."""

    def __init__(self, hashes, where):
        self.hashes, self.where = hashes, where


def lines_of(path, title):
    """(the lines between the title and the end, how many pictures the end says), once the end's MD5 is
    seen to be right."""
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        raise ValueError("there is no recording of the pictures: %s" % error) from None
    # (git may check a reference out with Windows' ends of line; the MD5 is of the others)
    data = data.replace(b"\r\n", b"\n")
    at = data.rfind(b"end ")
    end = re.fullmatch(rb"end (\d+) ([0-9a-f]{32})\n", data[at:]) if at > 0 and data[at - 1:at] == b"\n" else None
    if not end or hashlib.md5(data[:at]).hexdigest().encode() != end.group(2):
        raise ValueError("%s is cut short or changed: it does not end with the MD5 of what it has" % path)
    lines = data[:at].decode("ascii", "replace").splitlines()
    if not lines or lines[0] != title:
        raise ValueError("%s does not start with \"%s\"" % (path, title))
    return lines[1:], int(end.group(1))


def load(path):
    """The recording in a run's file."""
    lines, count = lines_of(path, TITLE)
    hashes = []
    for line in lines:
        found = re.fullmatch(r"(\d{5,}) ([0-9a-f]{32}|none)", line)
        if not found:
            raise ValueError("%s: \"%s\" is not a picture" % (path, line))
        if int(found.group(1)) != len(hashes):
            raise ValueError("%s: picture %d comes where %d should: one is missing, repeated or out of order"
                             % (path, int(found.group(1)), len(hashes)))
        if found.group(2) == "none":
            raise ValueError("%s: picture %d could not be read back" % (path, len(hashes)))
        hashes.append(found.group(2))
    if len(hashes) != count:
        raise ValueError("%s has %d pictures, and its run presented %d" % (path, len(hashes), count))
    return Recording(hashes, path)


def load_reference(path):
    """The recording a reference holds, with the digits it keeps of each hash."""
    lines, count = lines_of(path, REFERENCE_TITLE)
    hashes = []
    for number, line in enumerate(lines):
        found = re.fullmatch(r"(\d{5,}) ([0-9a-f]{%d})" % KEPT, line)
        if not found:
            raise ValueError("%s: \"%s\" is not a picture" % (path, line))
        first = int(found.group(1))
        if first != 0 if number == 0 else first <= last:
            raise ValueError("%s: picture %d is out of order" % (path, first))
        if number:
            hashes += [before] * (first - last)
        before, last = found.group(2), first
    if not lines or last >= count:
        raise ValueError("%s has more pictures than its end says, %d, or none" % (path, count))
    return Recording(hashes + [before] * (count - last), path)


def check_dumps(record, folder):
    """Each picture dumped in a run's folder has to be the one that was hashed."""
    for path in sorted(glob.glob(os.path.join(folder, "f*.bmp"))):
        found = re.fullmatch(r"f(\d+)\.bmp", os.path.basename(path))
        number = int(found.group(1)) if found else len(record.hashes)
        if number >= len(record.hashes):
            raise ValueError("%s is of no picture of the recording" % path)
        with open(path, "rb") as file:
            if hashlib.md5(file.read()).hexdigest() != record.hashes[number]:
                raise ValueError("%s is not the picture that was hashed" % path)


def ranges(numbers):
    """Numbers in order, as 1-3, 7."""
    out = []
    for number in numbers:
        if out and out[-1][1] == number - 1:
            out[-1][1] = number
        else:
            out.append([number, number])
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out[:12]) + (
        " and %d more stretches" % (len(out) - 12) if len(out) > 12 else "")


def first_difference(reference, now):
    """What differs between two recordings, the first picture first, or None."""
    digits = min(len(record.hashes[0]) if record.hashes else KEPT for record in (reference, now))
    differ = [number for number, (was, is_) in enumerate(zip(reference.hashes, now.hashes))
              if was[:digits] != is_[:digits]]
    told = []
    if differ:
        told.append("pictures: the first that differs is %d: %s in the reference, %s now; %d of %d do: %s" % (
            differ[0], reference.hashes[differ[0]], now.hashes[differ[0]], len(differ),
            min(len(reference.hashes), len(now.hashes)), ranges(differ)))
    if len(reference.hashes) != len(now.hashes):
        told.append("pictures: %d in the reference, %d now" % (len(reference.hashes), len(now.hashes)))
    return "; ".join(told) or None


# ── What tools/scenario.py calls ─────────────────────────────────

def settings(out, sc):
    """What turns the recording on, for a run in the folder 'out'."""
    return {"ROBOTECH_RECORD_PICTURES": os.path.join(out, FILE)}


def read(out, sc):
    """The recording of the run in the folder 'out'; ValueError when it is not whole."""
    record = load(os.path.join(out, FILE))
    if len(record.hashes) != sc["frames"]:
        raise ValueError("%s has %d pictures, and the scenario has %d" % (record.where, len(record.hashes),
                                                                          sc["frames"]))
    check_dumps(record, out)
    return record


def compare(record, reference_path):
    """None when a run's pictures are the reference's; if not, the first that differs and which others do."""
    return first_difference(load_reference(reference_path), record)


def save(record, reference_path):
    """Writes a run's recording as the reference."""
    text = REFERENCE_TITLE + "\n"
    for number, hash_ in enumerate(record.hashes):
        if not number or hash_[:KEPT] != record.hashes[number - 1][:KEPT]:
            text += "%05d %s\n" % (number, hash_[:KEPT])
    text += "end %d %s\n" % (len(record.hashes), hashlib.md5(text.encode()).hexdigest())
    with open(reference_path, "w", encoding="ascii", newline="\n") as file:
        file.write(text)


# ── The pictures themselves ──────────────────────────────────────

def asked_for(text):
    """The numbers of 1234,1300-1305."""
    out = set()
    for part in text.split(","):
        found = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not found or int(found.group(2) or found.group(1)) < int(found.group(1)):
            raise ValueError("\"%s\" is not a picture's number, nor two with a hyphen" % part)
        out |= set(range(int(found.group(1)), int(found.group(2) or found.group(1)) + 1))
    return sorted(out)


def dump(name, text, folder, exe):
    """Runs a scenario up to the last of the pictures asked for, and leaves them in 'folder': their paths."""
    import scenario
    wanted = asked_for(text)
    sc = scenario.load(os.path.join(scenario.SCENARIOS, name + ".txt"))
    if wanted[-1] >= sc["frames"]:
        raise ValueError("%s has %d pictures, from 0" % (name, sc["frames"]))
    scenario.EXE, scenario.RUNS = os.path.abspath(exe or scenario.EXE), os.path.abspath(folder)
    sc["frames"] = sc["dump"] = wanted[-1] + 1
    sc["expect"] = []
    os.environ["ROBOTECH_D3D11_DUMP_FRAMES"] = text
    _, ended, _, _ = scenario.run(name, sc)
    paths = [os.path.join(folder, name, "f%05d.bmp" % number) for number in wanted]
    if ended or not all(os.path.exists(path) for path in paths):
        raise ValueError("%s: %s" % (scenario.EXE, ended or "it did not dump all the pictures (a build from "
                                     "before ROBOTECH_D3D11_DUMP_FRAMES?)"))
    return paths


def pixels(path):
    """(width, height, the bytes of a row, the rows' bytes) of a BMP of the port's."""
    with open(path, "rb") as file:
        data = file.read()
    width, height = (int.from_bytes(data[at:at + 4], "little") for at in (18, 22))
    return width, height, width * 3 + 3 & ~3, data[54:]


def apart(path, other):
    """How two dumps differ, told."""
    width, height, row, a = pixels(path)
    if (width, height) != pixels(other)[:2]:
        return "another size"
    b = pixels(other)[3]
    count = most = 0
    left, top, right, bottom = width, height, -1, -1
    for y in range(height):
        start = (height - 1 - y) * row
        if a[start:start + row] == b[start:start + row]:
            continue
        for x in range(width):
            at = start + 3 * x
            if a[at:at + 3] != b[at:at + 3]:
                count += 1
                most = max(most, *(abs(p - q) for p, q in zip(a[at:at + 3], b[at:at + 3])))
                left, right = min(left, x), max(right, x)
                top, bottom = min(top, y), max(bottom, y)
    if not count:
        return "the same"
    return "%d pixels of %d differ, by %d of 255 at most, between (%d, %d) and (%d, %d)" % (
        count, width * height, most, left, top, right, bottom)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="a run's folder; with --dump, a scenario")
    ap.add_argument("other", nargs="?", help="another one, or a reference, to compare it with")
    ap.add_argument("--dump", metavar="PICTURES", help="run the scenario again and keep these pictures")
    ap.add_argument("--to", metavar="FOLDER", help="where --dump leaves them")
    ap.add_argument("--exe", action="append", help="the executable (tools/scenario.py's by default); two, to "
                                                   "compare their pictures")
    args = ap.parse_args()
    try:
        if args.dump:
            if not args.to or args.other or len(args.exe or []) > 2:
                ap.error("--dump takes one scenario, --to a folder and one --exe or two")
            if len(args.exe or []) < 2:
                print("\n".join(dump(args.run, args.dump, args.to, (args.exe or [None])[0])))
                return
            both = [dump(args.run, args.dump, os.path.join(args.to, str(number)), exe)
                    for number, exe in enumerate(args.exe, 1)]
            for pair in zip(*both):
                print("%s\n%s\n    %s" % (*pair, apart(*pair)))
            return
        if not args.other:
            ap.error("another run or a reference to compare it with, or --dump")

        def find(path):
            if os.path.isdir(path):
                record = load(os.path.join(path, FILE))
                check_dumps(record, path)
                return record
            return load_reference(path) if path.endswith(EXTENSION) else load(path)
        now, reference = find(args.run), find(args.other)
        found = first_difference(reference, now)
        print(found or "the same %d pictures" % len(now.hashes))
        sys.exit(1 if found else 0)
    except ValueError as error:
        print(error)
        sys.exit(2)


if __name__ == "__main__":
    main()
