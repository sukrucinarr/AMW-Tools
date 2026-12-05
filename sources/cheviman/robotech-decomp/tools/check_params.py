"""Checks a proposal of `param` lines against symbols/symbols.txt and the decompiled C.

    py -3.14 tools/check_params.py PROPOSAL [TODO.json]

A proposal of parameter names is lines `param  FUNCTION  REG  name  [STRUCT]  [# why]` (symbols.txt's own
syntax: REG a register, eax to edi, or an argument on the stack, arg0 up; STRUCT a structure the parameter
points at, which the decompiled C then reads it by: STRUCT_field(name); @STRUCT, a handle of one, whose
object the C reads so), `ret  FUNCTION  [REG]  STRUCT|@STRUCT  [# why]` lines (what FUNCTION hands back in
REG, eax unless said) and comment lines. This reads it against
the functions' signatures in src/decompiled/decompiled.c (written with the names the last build had:
build/symbols.before_types.txt, when it is there, takes them to today's by their address) and tells:

- a line that is no `param` line, or whose REG is none;
- a FUNCTION symbols.txt does not name;
- a REG the function's signature does not have (its outputs, p_eax..., are not parameters to name, but for
  one it also reads as it starts: uint32_t esi = *p_esi);
- for a function the decompiled C does not write (the C runtime's, the XDK's, one written by hand or left
  recompiled, which the decompiled C calls through x86_call: its callers' locals take the names), a REG
  outside the places its convention takes, where tools/callees.py knows them: the entry of one written by
  hand, the signature the last build found for its calls (analysis/callee_signatures.json), the XDK's
  conventions; one nothing knows is taken unchecked, and counted;
- a (FUNCTION, REG) named twice in the proposal, or that symbols.txt names already by another name (a line
  that gives the name symbols.txt has is taken: a STRUCT on it takes the place of symbols.txt's line);
- a STRUCT symbols.txt does not declare (a struct line with its size), or one for an output (p_eax...);
- a @STRUCT on a parameter symbols.txt gives a STRUCT is said, not told: the handle takes its place (the
  line's why should say why the STRUCT was wrong);
- a `ret` line of a FUNCTION symbols.txt does not name, a STRUCT it does not declare, a REG the decompiled
  C does not hand back (eax: the function returns a value; another: it writes p_REG), or a (FUNCTION, REG)
  typed twice; one of a function the decompiler does not write is taken unchecked, and counted;
- a name that is not snake_case (a lower-case letter, then lower-case letters, digits and _), a C keyword
  or a type, a register's or an argument's own name (eax, arg1, eax_2), the same name for two parameters
  of a function, or a name the function's C already uses for something else (a local, a call, a variable):
  the C would not compile, or would read as another thing. A line that gives a parameter symbols.txt
  names not yet its STRUCT alone, by its register's own name (`param F arg2 arg2 Entity`), is taken.

With TODO.json ({function: [registers]}, what a lane was given) it also says how many of those are named.
Hands back 1 if it tells anything. Writes nothing.
"""
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import callees
import symbols as S

DECOMPILED = os.path.join(REPO, "src", "decompiled", "decompiled.c")
BEFORE = os.path.join(REPO, "build", "symbols.before_types.txt")
HEADER = re.compile(r"^(?!static\b)[A-Za-z_][\w \*]*?\b(\w+)\(([^)]*)\)\s*$", re.M)
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
OWN = re.compile(r"^(e[abcd]x|e[sd]i|ebp|esp|arg\d+|p_\w+|f\d+|t\d+|stack_\w+|saved_\w+)(_\d+)?$")
RESERVED = set("""auto break case char const continue default do double else enum extern float for goto if
inline int long register restrict return short signed sizeof static struct switch typedef union unsigned
void volatile while bool true false uint8_t int8_t uint16_t int16_t uint32_t int32_t uint64_t int64_t
size_t null ignored zero negative overflow carry g_esp g_eax g_ecx g_edx g_ebx g_ebp g_esi g_edi""".split())


def signatures():
    """{today's name: (set of the registers its signature takes, set of the identifiers its C uses)}."""
    sym = S.load()
    today = sym["func"]
    was = S.load(BEFORE)["func"] if os.path.exists(BEFORE) else today
    address = {name: a for a, name in was.items()}
    src = open(DECOMPILED, encoding="utf-8", errors="replace").read()
    found = list(HEADER.finditer(src))
    out = {}
    for i, m in enumerate(found):
        a = address.get(m.group(1))
        if a is None or a not in today:
            continue
        body = src[m.end(): found[i + 1].start() if i + 1 < len(found) else len(src)]
        # without the comments: the next function's description comes right before its header, and a word
        # of a comment is no name of the C
        body = re.sub(r"/\*.*?\*/|//[^\n]*", " ", body, flags=re.S)
        params = {p.strip().split()[-1].lstrip("*") for p in m.group(2).split(",") if p.strip() and p.strip() != "void"}
        # (an output the function also reads as it starts, uint32_t esi = *p_esi: a parameter too)
        taken = {p for p in params if not p.startswith("p_")}
        taken |= {p[2:] for p in params if p.startswith("p_") and re.search(r"= \*%s;" % p, body)}
        # (or one it reads through its pointer before it writes it: MEM32(*p_esi + 0x194u))
        for p in params:
            first = re.search(r"\*%s\b(\s*=(?!=))?" % p, body) if p.startswith("p_") else None
            if first and not first.group(1):
                taken.add(p[2:])
        out[today[a]] = (taken, set(re.findall(r"[A-Za-z_]\w*", body)) | params)
        # what it hands back: eax when it returns a value, REG for each p_REG it writes
        RESULTS[today[a]] = ({"eax"} if not m.group(0).lstrip().startswith("void ") else set()) | \
            {p[2:] for p in params if p.startswith("p_")}
    return sym, out


RESULTS = {}    # today's name: the registers its C hands back (signatures())


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sym, known = signatures()
    functions = set(sym["func"].values())
    told, seen, by_function = 0, {}, {}
    places, unchecked = None, set()     # (callees.places(), read when a line needs it)
    rets, replaced = {}, []             # (function, register) of the ret lines: line; handles over structures

    def tell(n, text):
        nonlocal told
        told += 1
        if told <= 80:
            print("line %d: %s" % (n, text))

    for n, l in enumerate(open(sys.argv[1], encoding="utf-8").read().split("\n"), 1):
        f = l.partition("#")[0].split()
        if not f:
            continue
        if f[0] == "ret":
            found = S.entries([l])
            if not found or found[0]["kind"] != "ret":
                tell(n, "not a `ret FUNCTION [REG] STRUCT|@STRUCT` line: %s" % l[:70])
                continue
            e = found[0]
            if e["function"] not in functions:
                tell(n, "%s is no function of symbols.txt" % e["function"])
            elif not sym["structs"].get(e["struct"], {}).get("size"):
                tell(n, "%s is no structure of symbols.txt (no struct line)" % e["struct"])
            elif (e["function"], e["register"]) in rets:
                tell(n, "ret %s %s is on line %d already" % (e["function"], e["register"],
                                                          rets[(e["function"], e["register"])]))
            elif e["function"] not in RESULTS:
                unchecked.add(e["function"])
            elif e["register"] not in RESULTS[e["function"]]:
                tell(n, "%s hands back no %s (it hands back %s)" % (
                    e["function"], e["register"], ", ".join(sorted(RESULTS[e["function"]])) or "nothing"))
            rets.setdefault((e["function"], e["register"]), n)
            continue
        if f[0] != "param" or len(f) not in (4, 5):
            tell(n, "not a `param FUNCTION REG name [STRUCT]` line: %s" % l[:70])
            continue
        _, function, reg, name = f[:4]
        struct, handle = S.pointed(f[4] if len(f) == 5 else None)
        if len(f) == 5 and struct is None and handle is None:
            tell(n, "%s is no STRUCT and no @STRUCT" % f[4])
            continue
        if handle is not None:
            if not sym["structs"].get(handle, {}).get("size"):
                tell(n, "%s is no structure of symbols.txt (no struct line)" % handle)
                continue
            if (function, reg) in sym["param_structs"]:
                replaced.append("line %d: %s %s, a %s in symbols.txt, is a handle of a %s" % (
                    n, function, reg, sym["param_structs"][(function, reg)], handle))
            struct = handle     # (for the checks below: a parameter with a kind of its own)
        if struct is not None and not sym["structs"].get(struct, {}).get("size"):
            tell(n, "%s is no structure of symbols.txt (no struct line)" % struct)
            continue
        if not S.REGISTER_RE.match(reg):
            tell(n, "%s is no register and no argument" % reg)
            continue
        if function not in functions:
            tell(n, "%s is no function of symbols.txt" % function)
            continue
        if function not in known:
            # a callee the decompiler does not write: its place by its convention, where something knows it
            if places is None:
                places = callees.places()
            if function not in places:
                unchecked.add(function)
            elif reg not in places[function][0]:
                tell(n, "%s does not take %s (it takes %s, by %s)" % (
                    function, reg, ", ".join(sorted(places[function][0], key=lambda r: (r.startswith("arg"), len(r), r)))
                    or "nothing", places[function][1]))
                continue
            if struct is not None:
                tell(n, "%s is not decompiled: no STRUCT for its parameters' reads" % function)
                continue
            regs, used = {reg}, set()
        else:
            regs, used = known[function]
        # (a parameter symbols.txt names goes by that name in the C)
        if sym["params"].get((function, reg)) in regs:
            reg_in_c = sym["params"][(function, reg)]
        else:
            reg_in_c = reg
        if reg_in_c not in regs:
            tell(n, "%s does not take %s (it takes %s)" % (function, reg, ", ".join(sorted(regs)) or "nothing"))
            continue
        if (function, reg) in seen:
            tell(n, "%s %s is named on line %d already" % (function, reg, seen[(function, reg)]))
            continue
        if (function, reg) in sym["params"]:
            if sym["params"][(function, reg)] == name:
                # (the name it has: symbols.txt's own line, or one that adds its structure; no new name to check)
                seen[(function, reg)] = n
                by_function.setdefault(function, {})[name] = n
                continue
            tell(n, "%s %s is %s in symbols.txt already" % (function, reg, sym["params"][(function, reg)]))
            continue
        seen[(function, reg)] = n
        if name == reg and struct is not None:
            # (a parameter still called by its place, given its structure alone: the C keeps calling it so,
            # STRUCT_field(arg2); tools/infer_param_structs.py says nothing of a name)
            continue
        if not NAME.match(name):
            tell(n, "%s is not snake_case" % name)
        elif name in RESERVED or OWN.match(name):
            tell(n, "%s is a keyword, a type or a register's own name" % name)
        elif name in by_function.setdefault(function, {}):
            tell(n, "%s names two parameters of %s (line %d)" % (name, function, by_function[function][name]))
        elif name in used:
            tell(n, "%s's C already has a %s" % (function, name))
        else:
            by_function[function][name] = n
    print("%s: %d param lines for %d functions; %d told" % (
        os.path.relpath(sys.argv[1], REPO) if os.path.splitdrive(os.path.abspath(sys.argv[1]))[0].lower()
        == os.path.splitdrive(REPO)[0].lower() else sys.argv[1], len(seen), len({f for f, _ in seen}), told))
    if rets:
        print("  %d ret lines" % len(rets))
    for text in replaced:
        print("  " + text)
    if unchecked:
        print("  %d functions not decompiled whose places (or results) nothing knows, taken unchecked: %s" % (
            len(unchecked), ", ".join(sorted(unchecked)[:12]) + (" ..." if len(unchecked) > 12 else "")))
    if len(sys.argv) > 2:
        todo = json.load(open(sys.argv[2]))
        wanted = {(f, r) for f, regs in todo.items() for r in regs}
        print("of the %d parameters of the todo's %d functions, %d named" % (len(wanted), len(todo), len(wanted & set(seen))))
    sys.exit(1 if told else 0)


if __name__ == "__main__":
    main()
