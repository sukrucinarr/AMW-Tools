"""
Name:        faithful.py
Description: how much of the game's C is clean, the measure a port waits for (99% of the lines), and what
             each kind of leftover costs
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

arcade-decomp's noise_report.py (tools/core) has the measure its games started their ports with: the lines,
and the functions, with nothing but what the C has to keep to do what the original does (clean_measure,
faithful). It cannot be run here: it wants a game_profile, and its patterns are of the V60's, the 68000's
and the Z80's C (mem_read16, r1), so in the x86's they find almost nothing. This measures src/decompiled/
by two rules:

- "core": the core's rule with this C's spellings. A line is unclean with memory at a computed address, at
  a raw one or at a named place no field names, a switch on addresses of the original's code, a helper for
  the CPU's flags, a control flag, a result written back before a return, or a partial write. A few are
  counted more strictly than there: a control flag where it is used too, not only where it is declared, and
  a partial write in place (the core lets it by). Memory by address is never let by: there is no list of
  routines that work on memory whatever is there (MEMORY_ROUTINES) yet.
- "port", the one the 99% is measured with: the core's, and what is left of the CPU (the guest's stack, the
  registers shared with the recompiled code and the calls made its way, flags, unreachable()), and the
  locals named after a register, a stack slot, an argument's place or the x87's depth. The core's measure
  does not look at the names of locals, but the games that started with it hardly had one named after a
  register (The Simpsons 187, TMNT and OutRunners none): its 99% was of C that read by its names.

A line is one of a function's that is not blank nor a brace alone, its declarations among them. A function
is clean with every line clean and no parameter named after a register. The entries the recompiled code
calls (NAME_entry) are left out, and so is the C written by hand (src/game/).

The game's code that is still only recompiled is no line of the C, so it is told apart: its entries, and its
bytes in no function that is C (by the disassembler's ranges). The last line counts it as unclean, at the
lines a byte the decompiled C has: an estimate.

    py -3 tools/faithful.py            # both rules, and what each kind costs by the port's
    py -3 tools/faithful.py --core     # what each kind costs by the core's
    py -3 tools/faithful.py --src F    # another copy of decompiled.c

"alone" is how many lines would come out clean with only that kind gone (a line with two kinds counts for
neither).
noise_report.py keeps the totals and the counts of COUNTED in its baseline.
"""
import argparse
import bisect
import json
import os
import re
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import hand_functions  # noqa: E402  (the functions written by hand)
import symbols  # noqa: E402  (the names, for the places and the functions they name)
SOURCE = os.path.join(REPO, "src", "decompiled", "decompiled.c")
FUNCTIONS = os.path.join(REPO, "analysis", "disasm", "functions.json")
DECOMPILED = os.path.join(REPO, "analysis", "decompiled_functions.json")

HEAD = re.compile(r"^\w[\w \*]*?\b(\w+)\(([^;]*)\)\s*$")
REGISTER = r"(?:eax|ebx|ecx|edx|esi|edi|ebp)(?:_\d+)?"
REGISTER_PARAMETER = re.compile(r"(?<!\w)(?:p_)?(?:%s|f[0-7](?:_\d+)?)(?=[,)]|$)" % REGISTER)
ACCESS = r"\b(?:MEM(?:8|16|32|64|F|D)|FLOAT_AT)\("
MEMORY = re.compile(ACCESS)
RAW = re.compile(ACCESS + r"0x[0-9A-Fa-f]+u?\)")
STACK_MEMORY = re.compile(ACCESS + r"g_esp\b")
FRAME_POINTER = re.compile(r"(?m)^\t+(ebp(?:_\d+)?) = g_esp(?: [+-] \w+)?;")
COPY_BACK = re.compile(r"^\t+\*p_(\w+) = (?:\w+|\(\*p_\1 & 0x[0-9A-F]+u\) \| (?:\w+|\(\w+ & 0x[0-9A-F]+u\)));$")
CODE_CASE = r"\bcase 0x(?:0[0-9A-F]|1[0-5])[0-9A-F]{4}u:"     # an address of .text, written with six digits

# kind -> (what it is, its pattern in a line; None: worked out in kinds_of)
LINE_KINDS = {
    "memory": ("memory at a computed address: MEM32(p + n)", None),
    "places": ("memory at a raw address, or at a named place no field names", None),
    "frame_memory": ("memory of the guest's stack: MEM32(g_esp + n)", None),
    "switches": ("switches on addresses of the original's code",
                 re.compile(r"\bjump_target(?:_\d+)?\b|" + CODE_CASE)),
    "control_flags": ("control flags standing for a jump", re.compile(r"^\tbool |\bL_[0-9A-F]{6}\b|\bleave_loop\b")),
    "copy_backs": ("results written back before a return", None),
    "partial_writes": ("a part of a variable written: (x & ~0xFFFFu) | y",
                       re.compile(r"& (?:~0xF+u|0xFFFFFF00u|0xFFFF0000u|0xFFFF00FFu)\) \|")),
    "flag_helpers": ("the CPU's flags worked out by a helper", re.compile(r"\bx86_(?:carry|overflow)_\w+\(")),
    "stack": ("the guest's stack pointer, g_esp", re.compile(r"\bg_esp\b")),
    "registers_shared": ("registers shared with the recompiled code: g_eax...",
                         re.compile(r"\bg_(?:eax|ebx|ecx|edx|esi|edi|ebp)\b")),
    "calls": ("calls made the recompiled code's way: x86_call, x86_icall", re.compile(r"\bx86_(?:call|icall|jump)\(")),
    "flags": ("the CPU's flags as variables", re.compile(r"\b(?:zero|negative|overflow|carry)(?:_\d+)?\b")),
    "unreachable": ("unreachable()", re.compile(r"\bunreachable\(\)")),
    "registers": ("variables named after a register: eax, ecx_2", re.compile(r"\b(?:p_)?%s\b" % REGISTER)),
    "slots": ("stack slots named after their place, or the register they save: stack_4, saved_esi",
              re.compile(r"\bstack(?:_[0-9A-F]+)?(?:_\d+)?\b|\bsaved_\w+\b")),
    "arguments": ("arguments named after their place: arg0", re.compile(r"\barg\d+(?:_\d+)?\b")),
    "x87_names": ("x87 values named after their depth: f0", re.compile(r"\b(?:p_)?f[0-7](?:_\d+)?\b")),
}
CORE = {"memory", "places", "frame_memory", "switches", "control_flags", "copy_backs", "partial_writes", "flag_helpers"}
PORT = CORE | {"stack", "registers_shared", "calls", "flags", "unreachable", "registers", "slots", "arguments",
               "x87_names"}
# the kinds that go together, for what each costs: one round's work takes a whole group away
GROUPS = [
    ("registers", ("registers",)),
    ("the guest's stack", ("stack", "frame_memory")),
    ("calls the recompiled way", ("calls", "registers_shared")),
    ("slots and arguments", ("slots", "arguments")),
    ("x87 names", ("x87_names",)),
    ("memory at a computed address", ("memory",)),
    ("places without a field", ("places",)),
    ("switches on code addresses", ("switches",)),
    ("the CPU's flags", ("flags", "flag_helpers")),
    ("control flags", ("control_flags",)),
    ("copy-backs", ("copy_backs",)),
    ("partial writes", ("partial_writes",)),
    ("unreachable()", ("unreachable",)),
]

# the kinds noise_report.py keeps count of, over the functions' code (their descriptions left out):
# (key, what it is, its pattern; None: worked out in counted)
COUNTED = [
    ("decompiled_guest_stack", "the guest's stack pointer: g_esp", LINE_KINDS["stack"][1]),
    ("decompiled_shared_registers", "registers shared with the recompiled code: g_eax...",
     LINE_KINDS["registers_shared"][1]),
    ("decompiled_guest_calls", "calls made the recompiled code's way: x86_call(...), x86_icall(...)",
     LINE_KINDS["calls"][1]),
    ("decompiled_dead_reads", "registers read back from a call for nothing: ignored = g_ecx;",
     re.compile(r"(?m)^\t+ignored(?:_\d+)? = g_e\w\w;")),
    ("decompiled_code_switches", "switches on addresses of the original's code (their tables are in the XBE's)",
     re.compile(r"\bswitch \(jump_target(?:_\d+)?\)")),
    ("decompiled_code_cases", "the cases of those switches, each an address: case 0x0D4C76u:",
     re.compile(CODE_CASE)),
    ("decompiled_code_addresses", "functions as their address, a number: x = 0xA6770u", None),
    ("decompiled_hex_floats", "floats written as their bits: 0x3F4CCCCDu (by how the number looks)", None),
    ("decompiled_x87_calls", "the x87's helpers: x87_round(...)... (x87_float is in the float bits)",
     re.compile(r"\bx87_(?!float\()\w+\(")),
    ("decompiled_unreachable", "unreachable()", LINE_KINDS["unreachable"][1]),
]
TOTALS = [
    ("port_unclean_lines", "lines of the decompiled C not clean by the port's rule (tools/faithful.py)"),
    ("port_unclean_functions", "functions not clean by the port's rule"),
    ("core_unclean_lines", "lines not clean by the core's rule"),
    ("core_unclean_functions", "functions not clean by the core's rule"),
    ("game_recompiled_entries", "entries of the game's code (functions, and pieces of them) not in C"),
    ("game_recompiled_bytes", "their bytes, less those in a function that is in C"),
]
NUMBER = re.compile(r"(?<![&|^] )(?<![&|^] ~)\b0x([0-9A-F]{5,6})u\b(?!:)")
WORD_NUMBER = re.compile(r"(?<![&|^] )(?<![&|^] ~)\b0x([0-9A-F]{8})u\b")
CODE = (0x11000, 0x155400)      # the game's and the libraries' code in .text


def functions(text):
    """[(name, its parameters' text, its body's lines)] of a decompiled C file, but for the entries."""
    lines, found, at = text.split("\n"), [], 0
    while at < len(lines):
        head = HEAD.match(lines[at])
        if head is None or at + 1 >= len(lines) or lines[at + 1].rstrip() != "{":
            at += 1
            continue
        end = at + 2
        while end < len(lines) and lines[end].rstrip() != "}":
            end += 1
        if not head.group(1).endswith("_entry"):
            found.append((head.group(1), head.group(2), [line.rstrip("\r") for line in lines[at + 2:end]]))
        at = end + 1
    return found


def unnamed_place(sym):
    """The pattern of an access at a place symbols.txt names but no field does (as noise_report.py's)."""
    tables = sorted(v["name"] for v in sym["vars"].values() if v.get("struct"))
    inner = r"(?:[^()]|\((?:[^()]|\([^()]*\))*\))*"
    place = r"(?:\w+_VA(?:\(" + inner + r"\))?" + \
        ((r"|(?:" + "|".join(tables) + r")\(" + inner + r"\)") if tables else "") + ")"
    return re.compile(ACCESS + place + r"(?: \+ 0x[0-9A-F]+u)?\)")


def kinds_of(body, unnamed):
    """[(line, its kinds)] of a function's lines of code."""
    pointers = set(FRAME_POINTER.findall("\n".join(body)))
    through_frame = re.compile(ACCESS + "(?:" + "|".join(sorted(pointers)) + r")\b") if pointers else None
    out = []
    for at, line in enumerate(body):
        if line.strip() in ("", "{", "}"):
            continue
        kinds = {kind for kind, (_, pattern) in LINE_KINDS.items() if pattern is not None and pattern.search(line)}
        accesses = len(MEMORY.findall(line))
        if accesses:
            places = len(RAW.findall(line)) + len(unnamed.findall(line))
            frame = len(STACK_MEMORY.findall(line)) + (len(through_frame.findall(line)) if through_frame else 0)
            if places:
                kinds.add("places")
            if frame:
                kinds.add("frame_memory")
            if accesses > places + frame:
                kinds.add("memory")
        if COPY_BACK.match(line):
            after = at
            while after < len(body) and COPY_BACK.match(body[after]):
                after += 1
            if after < len(body) and body[after].strip().startswith("return"):
                kinds.add("copy_backs")
        out.append((line, kinds))
    return out


def looks_float(bits):
    """True if a 32-bit number reads as a float a person would write: a few digits, neither tiny nor huge."""
    if bits & 0x7FFFFFFF < 0x30000000:
        return False
    value = struct.unpack("<f", struct.pack("<I", bits))[0]
    if value != value or not 1e-5 < abs(value) < 1e8:
        return False
    digits = ("%.7g" % value).split("e")[0].replace("-", "").replace(".", "").lstrip("0")
    return len(digits) <= 6


def counted(measured, starts):
    """{key: its count} of COUNTED."""
    counts = {key: 0 for key, _, _ in COUNTED}
    for _, _, body in measured:
        code = "\n".join(body)
        for key, _, pattern in COUNTED:
            if pattern is not None:
                counts[key] += len(pattern.findall(code))
        numbers = [int(number, 16) for number in NUMBER.findall(code)]
        counts["decompiled_code_addresses"] += sum(1 for number in numbers
                                                   if CODE[0] <= number < CODE[1] and number in starts)
        counts["decompiled_hex_floats"] += sum(1 for number in WORD_NUMBER.findall(code)
                                               if looks_float(int(number, 16)))
    return counts


def not_in_c(sym, spans):
    """(the game's entries that are not C, the bytes in their ranges and in no function's that is, the bytes
    of the ones the decompiler writes)."""
    files = sorted(sym["files"])
    file_starts = [address for address, _, _ in files]
    in_c = {int(address, 16) for address in json.load(open(DECOMPILED, encoding="utf-8"))}
    by_hand = set(hand_functions.hand_functions()[0])

    def of_the_game(start):
        position = bisect.bisect_right(file_starts, start) - 1
        subject = files[position][1] if position >= 0 else ""
        # (39 of the CRT's, XAPI's and Bink's lie in stretches of .text given to the game's files)
        return not subject.startswith(("xdk/", "bink/")) \
            and not sym["func"].get(start, "").startswith(("crt_", "xapi_", "Bink", "krnl_"))

    game = {start: end for start, (end, section) in spans.items() if section == ".text" and of_the_game(start)}

    def covered(entries):
        found = set()
        for start in entries:
            found.update(range(start, game[start]))
        return found

    decompiled = covered(start for start in game if start in in_c)
    written = decompiled | covered(start for start in game if start in by_hand)
    left = [start for start in game if start not in in_c and start not in by_hand]
    return len(left), len(covered(left) - written), len(decompiled)


def measure(path=SOURCE):
    """({key: count} of COUNTED and TOTALS, the functions' lines by kind, the totals for the report)."""
    sym = symbols.load()
    spans = {int(f["start"], 16): (int(f["end"], 16), f["section"])
             for f in json.load(open(FUNCTIONS, encoding="utf-8"))}
    measured = functions(open(path, encoding="utf-8", errors="replace").read())
    unnamed = unnamed_place(sym)
    lines = [(name, parameters, kinds_of(body, unnamed)) for name, parameters, body in measured]
    counts = counted(measured, set(spans) | set(sym["func"]))
    total = sum(len(code) for _, _, code in lines)
    for rule, kinds in (("port", PORT), ("core", CORE)):
        counts[rule + "_unclean_lines"] = sum(1 for _, _, code in lines for _, found in code if found & kinds)
        counts[rule + "_unclean_functions"] = sum(
            1 for _, parameters, code in lines
            if REGISTER_PARAMETER.search(parameters) or any(found & kinds for _, found in code))
    counts["game_recompiled_entries"], counts["game_recompiled_bytes"], decompiled = not_in_c(sym, spans)
    return counts, lines, {"lines": total, "functions": len(lines), "bytes": decompiled}


def summary(counts, totals):
    """The report's lines: each rule's percentages, and the port's with the code not in C yet."""
    out = []
    for rule, what in (("port", "the port's rule (it starts at 99% of the lines)"), ("core", "the core's rule")):
        clean = totals["lines"] - counts[rule + "_unclean_lines"]
        whole = totals["functions"] - counts[rule + "_unclean_functions"]
        out.append("clean by %s: %d of %d lines (%.1f%%), %d of %d functions (%.1f%%)"
                   % (what, clean, totals["lines"], clean * 100 / max(totals["lines"], 1),
                      whole, totals["functions"], whole * 100 / max(totals["functions"], 1)))
    clean = totals["lines"] - counts["port_unclean_lines"]
    more = counts["game_recompiled_bytes"] * totals["lines"] / max(totals["bytes"], 1)
    out.append("with the game's code not in C yet (%d bytes) as unclean, about %.1f%% of the lines by the port's rule"
               % (counts["game_recompiled_bytes"], clean * 100 / max(totals["lines"] + more, 1)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--core", action="store_true", help="what each kind costs by the core's rule")
    ap.add_argument("--src", default=SOURCE, help="another copy of decompiled.c")
    args = ap.parse_args()
    counts, lines, totals = measure(args.src)
    print("\n".join(summary(counts, totals)))
    rule = CORE if args.core else PORT
    print("\n%-32s %8s %8s %7s   by %s rule"
          % ("kind", "lines", "alone", "alone%", "the core's" if args.core else "the port's"))
    rows = []
    for what, group in GROUPS:
        group = set(group) & rule
        if group:
            touched = [found & rule for _, _, code in lines for _, found in code if found & group]
            rows.append((sum(1 for found in touched if found <= group), len(touched), what))
    for alone, touched, what in sorted(rows, reverse=True):
        print("%-32s %8d %8d %6.2f%%" % (what, touched, alone, alone * 100 / max(totals["lines"], 1)))


if __name__ == "__main__":
    main()
