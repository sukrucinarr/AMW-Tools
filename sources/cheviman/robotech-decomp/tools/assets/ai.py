"""The AI's script: gcAIData/aidata.spt (class 0x22) as assets/ai/aidata.txt.

    py -3 tools/assets/ai.py            writes assets/ai/aidata.txt
    py -3 tools/assets/ai.py --check    builds the file again from the text: the game's bytes

gcAIData_Load (0xD6FA0) reads the record in four parts, one after the other, the first three as words
of 32 bits that are tags, some with values behind them (tools/ai_script.py and tools/ai_behaviours.py
tell what they are for):

    the rules        gcAIDataReadRules: 0xC8 a rule (its action's number, three words, its name in 50
                     bytes, its period), 0xD0 a condition of the rule (a word, the value asked for, its
                     parameter, the condition's number) and 0xD5 to add it, 0xCF the rule's end; 0xFDE8
                     ends the part
    the states       gcAIDataReadStates, 0x12C to 0x12D: 0x12E a state, 0x132 its number, 0x131 its name
                     in 50 bytes, 0x130 a rule it runs by its name in 100 bytes, 0x12F its end
    the behaviours   gcAIDataReadBehaviours, 0x191 to 0x192: 0x193 a behaviour, 0x195 the state it
                     starts in (the file writes it twice), 0x196 a word, 0x197 its name in 100 bytes,
                     0x199 a slot's number and 0x198 the name in 50 bytes of the state in that slot,
                     0x194 its end
    the themes       gcAIDataReadThemes, with no tags, until the word 0x63DD: a theme's number, a
                     version, its name in 256 bytes, a word that says the rest follows, and 15 words (16
                     from version 2) for the AI object: the behaviour's number first

The text is the file in its order, a line a tag or a value, written as tools/assets/levels.py writes a
level's (the same words, floats and texts in a fixed size); the indentation only shows what is inside
what:

    file_word = 1                               the word after the file's magic
    data: gcAIData "aidata"                     the record, its header on the next line
      vc = flags 0 stamp 0x3CDC28C1 version 0
      rule "GoAlerted"                          a tag with values behind it: each on a line below
        action = 14
        name = "GoAlerted" 50
      rule_end                                  a tag alone
      state_number = 0                          a tag with one value
      tag 0xCC                                  a tag with no name here
      theme "Default"                           no bytes of its own: the theme's values are below
      rest = hex ...                            what could not be read as the above, as it is
    trailer = hex 5643311a                      what the file has after the record
"""
import json, os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vc2
from levels import value_text, value_bytes, vc_header, word_text

DATA = os.path.join(vc2.RESOURCES, "gcAIData", "aidata.spt")
OUT = os.path.join(vc2.ASSETS, "ai", "aidata.txt")

# A tag's name here and the values behind it: (name, kind, bytes).
TAGS = {
    0xC8: ("rule", (("action", "u32", 4), ("word_04", "u32", 4), ("unscheduled", "u32", 4),
                    ("parameter", "u32", 4), ("name", "text", 50), ("period", "u32", 4))),
    0xCF: ("rule_end", ()),
    0xD0: ("condition", (("word_00", "u32", 4), ("value", "s32", 4), ("parameter", "u32", 4),
                         ("number", "u32", 4))),
    0xD5: ("condition_end", ()),
    0xFDE8: ("rules_end", ()),
    0x12C: ("states", ()), 0x12D: ("states_end", ()), 0x12E: ("state", ()), 0x12F: ("state_end", ()),
    0x191: ("behaviours", ()), 0x192: ("behaviours_end", ()), 0x193: ("behaviour", ()),
    0x194: ("behaviour_end", ()),
    0x63DD: ("themes_end", ()),
}
# The tags with one value, written `name = value`.
SINGLE = {0x132: ("state_number", "u32", 4), 0x131: ("state_name", "text", 50), 0x130: ("runs", "text", 100),
          0x195: ("starts_in", "u32", 4), 0x196: ("word_0C", "u32", 4), 0x197: ("behaviour_name", "text", 100),
          0x199: ("slot", "u32", 4), 0x198: ("slot_state", "text", 50)}
TAG_NUMBER = {name: number for number, (name, _) in TAGS.items()}
SINGLE_NUMBER = {name: number for number, (name, _, _) in SINGLE.items()}
OPENS = {"rule", "condition", "states", "state", "behaviours", "behaviour"}
# A theme's words: where AIThemeRead puts each in the AI object (tools/ai_behaviours.py's THEME_FIELDS).
THEME = (("behaviour", "s32"), ("word_38", "s32"), ("word_34", "s32"), ("word_2C", "s32"), ("word_24", "s32"),
         ("word_30", "s32"), ("word_40", "s32"), ("float_A4", "f32"), ("word_2AC", "s32"), ("word_2B0", "s32"),
         ("word_298", "s32"), ("word_29C", "s32"), ("word_2B4", "s32"), ("word_28", "s32"), ("flag_8", "s32"),
         ("word_2A0", "s32"))


def extract(d):
    """The file as the text file's lines, and what it holds by kind."""
    r = vc2.record_at(d, 8)
    if d[:4] != b"VC2\x1a" or r is None or r.cls != vc2.CLASS_NUMBER["gcAIData"] or r.flags & 1 or \
            vc_header(8, r.cls, r.flags, r.name, r.words, (r.stamp, r.version)) != d[8:r.payload - 4]:
        sys.exit("aidata.spt: no gcAIData at 8")
    lines = ["# aidata.spt: the AI's rules, states, behaviours and themes (tools/assets/ai.py).",
             "file_word = %s" % word_text(d[4:8]),
             "data: gcAIData %s" % json.dumps(r.name),
             "  vc = flags %d stamp 0x%08X version %d%s" % (r.flags, r.stamp, r.version,
                                                           " words " + r.words.hex() if r.words.strip(b"\0") else "")]
    count = {"rule": 0, "condition": 0, "state": 0, "behaviour": 0, "theme": 0, "unknown tags": 0, "rest": 0}
    p, depth = r.payload, 1
    good = (p, len(lines))                                  # the last place read whole, and the lines then

    def value(name, kind, n, level):
        nonlocal p
        if p + n > r.end:
            raise ValueError("past the record's end")
        lines.append("%s%s = %s" % ("  " * level, name, value_text(kind, d[p:p + n])))
        p += n

    def tags(end, known):
        """Tags and their values up to the tag `end`; `known`: which tags the part's reader takes."""
        nonlocal p, depth, good
        while True:
            if p + 4 > r.end:
                raise ValueError("past the record's end")
            tag = struct.unpack_from("<I", d, p)[0]
            if not known(tag):
                raise ValueError("tag 0x%X at 0x%X" % (tag, p))
            p += 4
            if tag in SINGLE:
                value(*SINGLE[tag], depth)
            elif tag in TAGS:
                name, fields = TAGS[tag]
                if name.endswith("_end") and name[:-4] in OPENS:
                    depth -= 1
                at = len(lines)
                lines.append("  " * depth + name)
                for f in fields:
                    value(*f, depth + 1)
                    if f[0] == "name":
                        lines[at] += " " + json.dumps(d[p - f[2]:p].split(b"\0")[0].decode("latin-1"))
                if name in OPENS:
                    depth += 1
                if name in count:
                    count[name] += 1
            else:
                lines.append("%stag 0x%X" % ("  " * depth, tag))
                count["unknown tags"] += 1
            good = (p, len(lines))
            if tag == end:
                return

    try:
        tags(0xFDE8, lambda t: 0xC8 <= t <= 0xD5 or t == 0xFDE8)
        tags(0x12D, lambda t: 0x12C <= t <= 0x132)
        tags(0x192, lambda t: 0x191 <= t <= 0x199)
        while struct.unpack_from("<I", d, p)[0] != 0x63DD:
            version = struct.unpack_from("<I", d, p + 4)[0]
            lines.append("  theme %s" % json.dumps(d[p + 8:p + 264].split(b"\0")[0].decode("latin-1")))
            value("number", "u32", 4, 2)
            value("version", "u32", 4, 2)
            value("name", "text", 256, 2)
            has = struct.unpack_from("<I", d, p)[0]
            value("has_ai", "u32", 4, 2)
            if has:
                for name, kind in THEME[:15 + (version > 1)]:
                    value(name, kind, 4, 2)
            count["theme"] += 1
            good = (p, len(lines))
        tags(0x63DD, lambda t: t == 0x63DD)
    except (ValueError, struct.error) as e:
        sys.stderr.write("aidata.spt: %s: the rest kept in hexadecimal\n" % e)
        p = good[0]
        del lines[good[1]:]
    if p < r.end:
        lines.append("  rest = hex %s" % d[p:r.end].hex())
        count["rest"] = r.end - p
    if len(d) > r.end:
        lines.append("trailer = hex %s" % d[r.end:].hex())
    return lines, count


def build(lines):
    """The file's bytes from the text file's lines."""
    out = bytearray(b"VC2\x1a")
    end = None
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        name, mark, rest = s.partition(" = ")
        if s.startswith("data: "):
            cls, _, obj = s[6:].partition(" ")
            head = (vc2.CLASS_NUMBER[cls], json.loads(obj))
        elif mark and name == "vc":
            w = s.split()
            out += vc_header(len(out), head[0], int(w[3]), head[1], bytes.fromhex(w[9]) if len(w) > 9 else b"",
                             (int(w[5], 0), int(w[7])))
            end = len(out)
            out += b"\0\0\0\0"
        elif mark and name == "trailer":
            struct.pack_into("<I", out, end, len(out))
            end = None
            out += value_bytes(rest)
        elif mark:
            if name in SINGLE_NUMBER:
                out += struct.pack("<I", SINGLE_NUMBER[name])
            out += value_bytes(rest)
        else:
            word = s.split()[0]
            if word == "tag":
                out += struct.pack("<I", int(s.split()[1], 0))
            elif word in TAG_NUMBER:
                out += struct.pack("<I", TAG_NUMBER[word])
            elif word != "theme":
                raise ValueError("not a line of the AI's text: %r" % s[:80])
    if end is not None:
        struct.pack_into("<I", out, end, len(out))
    return bytes(out)


def main():
    d = open(DATA, "rb").read()
    if "--check" in sys.argv:
        built = build(open(OUT, encoding="utf-8").read().split("\n"))
        same = built == d
        print("ai: the file built from %s is %s the game's (%d bytes)" %
              (os.path.relpath(OUT, vc2.REPO), "identical to" if same else "NOT", len(d)))
        if not same:
            at = next((i for i, (a, b) in enumerate(zip(built, d)) if a != b), min(len(built), len(d)))
            print("  differs at 0x%X (built %d bytes): built %s, the game's %s" % (
                at, len(built), built[at:at + 8].hex(), d[at:at + 8].hex()))
        sys.exit(0 if same else 1)
    lines, count = extract(d)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("ai: %d rules with %d conditions, %d states, %d behaviours, %d themes to %s (%d bytes of text)" % (
        count["rule"], count["condition"], count["state"], count["behaviour"], count["theme"],
        os.path.relpath(OUT, vc2.REPO), os.path.getsize(OUT)))
    print("  %d tags with no name here, %d bytes kept in hexadecimal" % (count["unknown tags"], count["rest"]))


if __name__ == "__main__":
    main()
