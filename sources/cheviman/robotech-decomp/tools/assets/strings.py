"""The game's texts: main.pak's vcStringManager "stringtable" (class 0x12) as assets/text/strings.txt.

    py -3 tools/assets/strings.py            writes assets/text/strings.txt
    py -3 tools/assets/strings.py --check    builds the record again from the text: the game's bytes

The record (vcStringManager_Load, 0x1121C0): how many texts, the size of the texts' block, the first
free number, how much of the block is used; a text's entry (its name in 16 bytes, where its text starts
in the block); the block. The code asks for a text by its number, an entry's place.

In the block every text ends in a 0: the first starts at 4, and each one after it 4 past the 0 of the
one before (2,006 of the 2,049; the others leave more room). The text file says so only where it is not so:

    0x796 IDS_CHEAT_P9 = "..."            a text: its number, its name, the text as a JSON string
    0x2EF IDS_X @31203 = "..."            one that does not start where the one before leaves it
    0x4A5 IDS_VCS_T ~544c45 = "..."       one with bytes after its name's 0 (in hexadecimal)
    hole 1234 = 6f6c64                    bytes of the block no text covers that are not 0
"""
import json, os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc2

PAK = os.path.join(vc2.RESOURCES, "vcPak", "main.pak")
OUT = os.path.join(vc2.ASSETS, "text", "strings.txt")


def find(d):
    found = list(vc2.records(d, cls=vc2.CLASS_NUMBER["vcStringManager"]))
    if len(found) != 1:
        sys.exit("main.pak has %d string tables" % len(found))
    return found[0]


def extract(d, r):
    """The record as the text file's lines."""
    count, size, free, used = struct.unpack_from("<4I", d, r.payload)
    entries = r.payload + 16
    block = entries + count * 20
    lines = ["# The game's texts by number (tools/assets/strings.py, from main.pak).",
             "record = %s" % d[r.at:r.payload].hex(),
             "block = %d free %d used %d pad %d" % (size, free, used, r.end - block - size)]
    covered = bytearray(size)
    expected = 4
    for n in range(count):
        raw = d[entries + n * 20:entries + n * 20 + 16]
        offset = struct.unpack_from("<i", d, entries + n * 20 + 16)[0]
        zero = raw.index(b"\0")
        line = "0x%03X %s" % (n, raw[:zero].decode("ascii"))
        if raw[zero:].strip(b"\0"):
            line += " ~%s" % raw[zero + 1:].rstrip(b"\0").hex()
        if offset < 0:
            lines.append(line + " @%d" % offset)
            continue
        end = d.index(b"\0", block + offset) - block
        if offset != expected:
            line += " @%d" % offset
        covered[offset:end] = b"\1" * (end - offset)
        expected = max(expected, end + 4)
        lines.append("%s = %s" % (line, json.dumps(d[block + offset:block + end].decode("latin-1"),
                                                  ensure_ascii=False)))
    p = 0
    while p < size:                                         # what no text covers and is not 0
        if covered[p] or d[block + p] == 0:
            p += 1
            continue
        q = p
        while q < size and not covered[q] and d[block + q]:
            q += 1
        lines.append("hole %d = %s" % (p, d[block + p:block + q].hex()))
        p = q
    return lines


def build(lines):
    """The record's bytes from the text file's lines."""
    head, entries, texts, holes = None, [], [], []
    for line in lines:
        if not line or line.startswith("#"):
            continue
        if line.startswith("record = "):
            head = bytes.fromhex(line[9:])
        elif line.startswith("block = "):
            w = line.split()
            size, free, used, pad = int(w[2]), int(w[4]), int(w[6]), int(w[8])
        elif line.startswith("hole "):
            w = line.split()
            holes.append((int(w[1]), bytes.fromhex(w[3])))
        else:
            left, _, text = line.partition(" = ")
            w = left.split()
            name, offset = w[1].encode("ascii") + b"\0", None
            for extra in w[2:]:
                if extra[0] == "~":
                    name += bytes.fromhex(extra[1:])
                else:
                    offset = int(extra[1:])
            entries.append([name.ljust(16, b"\0"), offset, json.loads(text).encode("latin-1") if _ else None])
    block = bytearray(size)
    expected = 4
    out = bytearray(struct.pack("<4I", len(entries), size, free, used))
    for name, offset, text in entries:
        if text is None:
            out += name + struct.pack("<i", offset)
            continue
        offset = expected if offset is None else offset
        block[offset:offset + len(text)] = text
        expected = max(expected, offset + len(text) + 4)
        out += name + struct.pack("<i", offset)
    for offset, raw in holes:
        block[offset:offset + len(raw)] = raw
    return head + bytes(out) + bytes(block) + b"\0" * pad


def main():
    d = open(PAK, "rb").read()
    r = find(d)
    if "--check" in sys.argv:
        built = build(open(OUT, encoding="utf-8").read().split("\n"))
        same = built == d[r.at:r.end]
        print("strings: the record built from %s is %s the game's (%d bytes)" %
              (os.path.relpath(OUT, vc2.REPO), "identical to" if same else "NOT", r.end - r.at))
        sys.exit(0 if same else 1)
    lines = extract(d, r)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("strings: %d texts to %s" % (sum(1 for l in lines if l.startswith("0x")), os.path.relpath(OUT, vc2.REPO)))


if __name__ == "__main__":
    main()
