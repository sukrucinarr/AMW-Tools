# license:BSD-3-Clause
# copyright-holders:Sebastian Toyos
"""
Name:        prepare.py
Description: what Ghidra needs to read the game: its image and the names known so far (console-decomp's
             prepare.py), and the types this project knows
Version:     0.1.0
Created:     11-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

Ghidra is for reading what tools/decompile.py does not lift yet: its C never goes into the build. The
scripts and the method are console-decomp's (tools/console/xbox/ghidra, tools/console/xbox/docs/ghidra.md).
This runs its prepare.py, which writes the XBE as a flat image (analysis/ghidra/flat.bin), the list
XboxSeed.java marks before the analysis (analysis/ghidra/seed.txt) and prints Ghidra's commands; and then
writes what is this project's own, analysis/ghidra/types.txt for XboxTypes.java, from symbols.txt and
analysis/decompiled_signatures.json.

    py -3 tools/ghidra/prepare.py
"""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "analysis", "ghidra")     # where the image, the list and Ghidra's project go
os.makedirs(HERE, exist_ok=True)
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, os.path.join(REPO, "tools", "console"))    # console-decomp: its x86 frontend
import symbols  # noqa: E402
from x86 import disassembler  # noqa: E402

program = disassembler.Program()
base = min(s[1] for s in program.sections)
end = max(s[1] + s[2] for s in program.sections)
subprocess.run([sys.executable, os.path.join(REPO, "tools", "console", "xbox", "ghidra", "prepare.py")],
               cwd=REPO, check=True)

sym = symbols.load()
# types.txt, for XboxTypes.java: symbols.txt's structures and variables, and the registers and
# arguments tools/decompile.py found each function takes (analysis/decompiled_signatures.json)
#   struct NAME SIZE / field STRUCT OFFSET NAME TYPE COUNT / var ADDRESS NAME TYPE COUNT / sig ADDRESS ARGUMENTS REGISTERS
# (hexadecimal but for the counts; COUNT 0 for one, -1 for an array of a length not given)
SAVED = {"ebx", "ebp", "esi", "edi"}
types = []
for name, struct in sorted(sym["structs"].items()):
    if not struct.get("size"):
        continue
    types.append("struct %s %X" % (name, struct["size"]))
    for field in sorted(struct["fields"], key=lambda f: f["offset"]):
        if field.get("embed"):
            # a record of another structure in place: its bytes, as the field was before it had a type
            types.append("field %s %X %s u8 %d" % (name, field["offset"], field["name"],
                                                  symbols.field_size(field, sym["structs"]) or -1))
            continue
        kind, count = symbols.TYPE_RE.match(field["type"]).groups()
        types.append("field %s %X %s %s %d" % (name, field["offset"], field["name"], kind,
                                              0 if count is None else int(count) if count else -1))
for address, var in sorted(sym["vars"].items()):
    if not base <= address < end:
        continue
    if var.get("struct"):
        kind, count = symbols.STRUCT_TYPE_RE.match(var["type"]).groups()
        if kind not in sym["structs"]:
            continue
    else:
        kind, count = symbols.TYPE_RE.match(var["type"]).groups()
    types.append("var %08X %s %s %d" % (address, var["name"], kind, 0 if count is None else int(count) if count else -1))
signatures = os.path.join(REPO, "analysis", "decompiled_signatures.json")
taken = 0
if os.path.exists(signatures):
    for key, signature in sorted(json.load(open(signatures)).items()):
        registers = [name[2:] for name in signature["registers"]]
        if SAVED <= set(registers):
            # the four it saves on entry and puts back, which it may leave as they were: not what it takes
            registers = [name for name in registers if name not in SAVED]
        if registers:
            types.append("sig %08X %d %s" % (int(key, 16), signature["arguments"], ",".join(registers)))
            taken += 1
with open(os.path.join(HERE, "types.txt"), "w", encoding="ascii", newline="\n") as out:
    out.write("\n".join(types) + "\n")
print("types.txt: %d structures, %d variables, %d functions that take a register"
      % (len(sym["structs"]), sum(1 for line in types if line.startswith("var ")), taken))
