"""
Name:        callees.py
Description: the parameters of the functions the decompiled C calls without writing them: by what name,
             and in which register or stack place each one takes them
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

The decompiled C calls the functions it does not write (the C runtime's, the XDK's, the ones written by
hand in src/game/, the ones that stay recompiled) through x86_call, their arguments in locals of the
caller. Those locals take the name the callee gives the place, as the arguments of a call of a decompiled
function do (tools/decompile.py, the core's FunctionWriter.passed_name). The names, by function:

- symbols.txt's param lines, of any function: `param crt_free arg0 ptr`;
- for a function written by hand (src/game/**/*.c, ENTRY_<convention>(NAME): NAME_entry is NAME's), the
  names its C prototype gives its parameters, put in the places its entry takes them from
  (ENTRY_CDECL2: arg0, arg1; ENTRY_THISCALL0_VOID: ecx; ENTRY_REGISTERS_VOID(NAME, g_eax, ARG32(0)):
  eax, arg0). A param line wins over the prototype.

And the places each takes (tools/check_params.py checks a param line of a function the decompiler does not
write against them), from what knows best: the entry of one written by hand; the signature the last
`decompile.py build` found for the ones the decompiled C calls (analysis/callee_signatures.json); the XDK's
conventions (symbols/xdk_symbols.json, XbSymbolDatabase's: stdcall's arguments pushed, thiscall's object in
ecx). None for a function nothing says.

This file is not part of decompile.py's analysis key: a change of it rewrites the C only.
"""
import glob
import json
import os
import re
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import symbols  # noqa: E402

GAME = os.path.join(REPO, "src", "game")
CALLEE_SIGNATURES = os.path.join(REPO, "analysis", "callee_signatures.json")
XDK = os.path.join(REPO, "symbols", "xdk_symbols.json")

# ENTRY_CDECL2(vcObjectGet), ENTRY_CDECL1_VOID(...), ENTRY_THISCALL0_VOID(...), ENTRY_VARARGS1(vcFormat),
# ENTRY_REGISTERS_VOID(vcSceneObjectUnlink, g_eax, g_esi, g_ebx)
ENTRY = re.compile(r"(?m)^ENTRY_([A-Z]+)(\d*)(?:_VOID|_FLOAT)?\((\w+)((?:,.*)?)\)\s*$")
# a name a parameter may take: snake_case, and none of the decompiler's own (a register's, an argument's)
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
OWN = re.compile(r"^(e[abcd]x|e[sd]i|ebp|esp|arg\d+|p_\w+|f\d+|t\d+|stack_\w+|saved_\w+)(_\d+)?$")
RESERVED = set("""auto break case char const continue default do double else enum extern float for goto if
inline int long register restrict return short signed sizeof static struct switch typedef union unsigned
void volatile while bool true false null ignored zero negative overflow carry this errno""".split())


def usable(name):
    """True for a name a caller's local may take."""
    return bool(NAME.match(name)) and name not in RESERVED and not OWN.match(name)


def _prototype(text, name):
    """The names of the parameters of the function 'name' the C 'text' defines, in order; None if it does
    not define it."""
    found = re.search(r"(?m)^(?!static\b)[A-Za-z_][\w \*]*?\b%s\s*\(([^)]*)\)\s*(?:\{|$)" % re.escape(name), text)
    if found is None:
        return None
    names = []
    for piece in found.group(1).split(","):
        piece = piece.strip()
        if not piece or piece == "void":
            continue
        word = re.findall(r"[A-Za-z_]\w*", piece)
        names.append(word[-1] if word else None)
    return names


def hand_entries():
    """{NAME: (places in order, the C prototype's names in order or None)} of the functions written by hand:
    the places their entries take their parameters from ("eax", "arg0"...; None for one the entry hands
    no single place, the va_list of ENTRY_VARARGS1)."""
    out = {}
    for path in sorted(glob.glob(os.path.join(GAME, "**", "*.c"), recursive=True)):
        text = open(path, encoding="utf-8").read()
        for convention, count, name, listed in ENTRY.findall(text):
            count = int(count or 0)
            if convention == "CDECL":
                places = ["arg%d" % n for n in range(count)]
            elif convention == "VARARGS":
                places = ["arg%d" % n for n in range(count)] + [None]   # (then the rest, as a va_list)
            elif convention == "THISCALL":
                places = ["ecx"] + ["arg%d" % n for n in range(count)]
            elif convention == "REGISTERS":
                places = []
                for item in (piece.strip() for piece in listed.split(",") if piece.strip()):
                    register = re.fullmatch(r"g_(e[abcd]x|e[sd]i|ebp)", item)
                    argument = re.fullmatch(r"ARG32\((\d+)\)", item)
                    places.append(register.group(1) if register else "arg%s" % argument.group(1) if argument else None)
            else:
                continue
            out[name] = (places, _prototype(text, name))
    return out


def parameter_names(sym=None):
    """{function: {place: name}}: what the callers' locals that hold a function's arguments are called,
    for any function symbols.txt names (the decompiler takes the ones it does not write from here)."""
    sym = sym or symbols.load()
    out = {}
    for name, (places, names) in hand_entries().items():
        if names is None or len(names) != len(places):
            continue    # (a prototype the entry does not match: nothing sure)
        for place, parameter in zip(places, names):
            if place is not None and parameter is not None and usable(parameter):
                out.setdefault(name, {})[place] = parameter
    for (function, place), name in sym["params"].items():
        out.setdefault(function, {})[place] = name
    return out


def _xdk_places(sym):
    """{function: places} by XbSymbolDatabase's conventions, for the XDK's functions symbols.txt names at
    the address the database finds them."""
    if not os.path.exists(XDK):
        return {}
    out = {}
    for item in json.load(open(XDK)):
        if item.get("kind") != "function":
            continue
        name = sym["func"].get(int(item["address"], 16))
        if name is None:
            continue
        places, pushed = set(), 0
        for parameter in item.get("params", ()):
            where = parameter.split()[0]
            if where == "psh":
                places.add("arg%d" % pushed)
                pushed += 1
            elif where in ("ecx", "edx", "cl"):
                places.add("ecx" if where == "cl" else where)
            else:
                places = None
                break
        if places is not None:
            out[name] = places
    return out


def places():
    """{function: (the places it takes its parameters from, what says so)} of the functions the decompiler
    does not write, as far as anything knows them."""
    sym = symbols.load()
    out = {}
    for name, (places_, _) in hand_entries().items():
        out[name] =({place for place in places_ if place is not None}, "its entry in src/game/")
    if os.path.exists(CALLEE_SIGNATURES):
        for name, signature in json.load(open(CALLEE_SIGNATURES)).items():
            if name not in out:
                out[name] = (set(signature["registers"]) | {"arg%d" % n for n in range(signature["arguments"])},
                             "its calls in the decompiled C (%s)" % os.path.relpath(CALLEE_SIGNATURES, REPO))
    for name, places_ in _xdk_places(sym).items():
        out.setdefault(name, (places_, "the XDK's convention (symbols/xdk_symbols.json)"))
    return out


if __name__ == "__main__":
    names = parameter_names()
    hand = hand_entries()
    print("%d functions written by hand, %d of them with their parameters' names from the prototype" % (
        len(hand), sum(1 for name in hand if any(True for _ in names.get(name, {})))))
    for name in sorted(hand):
        print("  %-32s %s" % (name, " ".join("%s=%s" % item for item in sorted(names.get(name, {}).items()))))
