"""
Name:        check_scripts.py
Description: checks that xemu's reader of pad scripts makes of each what the port's makes
Version:     0.1.0
Created:     01-12-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

A scenario's pad script is read twice, by the port (src/input_bridge.c) and by xemu's reference build
(ui/xemu-reference-script.c, which xemu-reference.patch adds). If they made different things of it, the two
would play different games and the comparison would be of that. This builds both readers as they are,
without the game and without xemu (scripts_port.c, scripts_xemu.c), hands them one list of scripts and
compares the XINPUT_STATE each gives, all 22 bytes of it, frame by frame:

- both play it: every frame's bytes have to be the same, and the packet number has to move at the same ones
- the port refuses it: xemu has to, and the game would end
- the port plays it and xemu cannot (a pad other than the first, a step in milliseconds): xemu has to
  refuse it, and say which
- no step at all: the port reads the host's pads, which is no scenario; both have to tell it apart

It also checks xemu_reference.py's own rule (unplayable), which decides before xemu is run: it must never
let by what xemu's reader refuses.

    py -3 tools/reference/xemu/check_scripts.py [--xemu ../xemu] [--seed N]

The list is the cases below, every script of tests/scenarios and of tools/check_pads.py, and as many made
at random from the pieces of the format, whole and spoilt, always the same ones for a seed. It needs MSVC
(the port's compiler) and MSYS2's MINGW64 gcc (xemu's); what it builds is left in build/tests/.
"""
import argparse
import glob
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import conformance
import scenario
import xemu_reference

OUT = os.path.join(REPO, "build", "tests", "scripts")
TOOLKIT = os.path.join(os.path.dirname(REPO), "xboxrecomp", "src")
BUTTONS = "a b x y black white lt rt up down left right start back lthumb rthumb".split()
AXES = ["lx", "ly", "rx", "ry"]
ROOM = 512          # the steps both readers have room for

PLAYED, REFUSED, NOT_XEMU, NONE = "played alike", "refused by both", "the port's only", "no step"
# each case and what has to come of it
CASES = [
    ("f360:a", PLAYED), ("f0:a", PLAYED), ("f1:a+b+x+y+black+white+lt+rt:3", PLAYED),
    ("f10:up+down+left+right+start+back+lthumb+rthumb", PLAYED), ("f10:p0.a", PLAYED),
    ("f10:p0.lx=100+ly=-100+rx=50+ry=-50:20", PLAYED), ("f10:lx=1,f12:lx=-1,f14:lx=0", PLAYED),
    # the default hold is 9 frames, and a step held for none holds nothing
    ("f10:a", PLAYED), ("f10:a:9", PLAYED), ("f10:a:0,f12:lx=100:0", PLAYED), ("f10:a:1", PLAYED),
    # two steps at once: their buttons add up, and the last one written wins an axis, even with a 0
    ("f10:lx=100:20,f15:lx=-100:5", PLAYED), ("f15:lx=-100:5,f10:lx=100:20", PLAYED),
    ("f10:ly=80:20,f14:ly=0:4,f16:a", PLAYED), ("f10:lx=20+lx=90:5", PLAYED), ("f10:a:20,f12:a+b:3", PLAYED),
    ("f10:lx=100+a:30,f20:ly=100+b:30,f30:rx=-100+rthumb:30", PLAYED),
    # every percentage, and the odd ones C's numbers take: spaces before, zeros, a minus zero
    (",".join("f%d:lx=%d+ry=%d:2" % (i + 100, i, -i) for i in range(-100, 101)), PLAYED),
    ("f10:lx=  50:5", PLAYED), ("f10:lx=\t-7:5", PLAYED), ("f10:lx=000100:5", PLAYED), ("f10:lx=-0:5", PLAYED),
    # numbers too big are the biggest there is
    ("f4294967295:a:1", PLAYED), ("f99999999999999999999:a", PLAYED), ("f10:a:99999999999999999999", PLAYED),
    ("f4294967290:a:99", PLAYED), ("f0000000010:a:05", PLAYED),
    # empty entries are passed over
    (",,f10:a,,f20:b,", PLAYED), ("", NONE), (",", NONE), (",,,", NONE),
    # as many steps as there is room for, and one more
    (",".join("f%d:a" % (10 * i) for i in range(ROOM)), PLAYED),
    (",".join("f%d:a" % (10 * i) for i in range(ROOM + 1)), REFUSED),
    # none of these is a step
    *((bad, REFUSED) for bad in (
        "f10:lx=101", "f10:lx=-101", "f10:lx=", "f10:lx=-", "f10:lx=+50", "f10:lx=5x", "f10:lx=0x10", "f10:lx=5 ",
        "f10:lx=99999999999999999999", "f10:lx", "f10:lz=5", "f10:LX=5", "f10: lx=5", "f10:jump", "f10:A",
        "f10:a+", "f10:+a", "f10:a++b", "f10:", "f10", "f", "f:a", ":a", "a", "F10:a", " f10:a", "f 10:a",
        "f-10:a", "f+10:a", "f10.5:a", "f10:a:", "f10:a:long", "f10:a:5x", "f10:a:-5", "f10:a:5:6", "f10:a: 5",
        "f10:p4.a", "f10:p0.", "f10:p0a", "f10:p0.p0.a", "f10:p.a", "f10:P0.a", "f10:p00.a", "f10:p1", "soon:a",
        "f10:a,f20:b:", "f10:a, f20:b", "f10:a;f20:b", "f10:a\tb", "f10:lthumb=5", "10", "10:", "10:nothing",
        "10:p1.nothing", "f10:p1.lx=101", "f10:p2.a+")),
    # the port's only: other pads, and steps in milliseconds
    *((only, NOT_XEMU) for only in (
        "f10:p1.a", "f10:p2.lx=100", "f10:p3.rthumb:5", "f10:a,f20:p1.b", "10:a", "10:lx=100:50", "900:p0.a",
        "10:p1.a", "f10:a,20:b")),
]


def entries(script):
    return [entry for entry in script.split(",") if entry]


def only_the_ports(script):
    """Whether a script the port plays has a step that xemu must not: of another pad, or in milliseconds."""
    return any(not entry.startswith("f") or re.match(r"f[0-9]+:p[1-3]\.", entry) for entry in entries(script))


def frames_of(script):
    """The frames to look at: the first ones, and those where each step begins and ends, and beside them."""
    wanted = set(range(60))
    for at, hold in re.findall(r"f([0-9]+):[^:,]*(?::([0-9]+))?", script):
        start, length = min(int(at), 0xFFFFFFFF), min(int(hold or 9), 0xFFFFFFFF)
        for edge in (start, start + length):
            wanted.update(frame for frame in range(edge - 2, edge + 3) if 0 <= frame <= 0xFFFFFFFF)
    return sorted(wanted)


def made_up(seed, count):
    """Scripts put together at random out of the format's pieces, half of them then spoilt."""
    chance = random.Random(seed)

    def control():
        if chance.random() < 0.5:
            return chance.choice(BUTTONS)
        return "%s=%d" % (chance.choice(AXES), chance.choice((0, 100, -100, chance.randint(-100, 100),
                                                             chance.randint(-130, 130))))

    def step():
        out = ("" if chance.random() < 0.03 else "f") + str(chance.randint(0, 200)) + ":"
        out += chance.choice([""] * 8 + ["p0."] * 3 + ["p%d." % chance.randint(1, 4)])
        out += "+".join(control() for _ in range(chance.choice((1, 1, 2, 3))))
        return out + (":%d" % chance.choice((0, 1, 5, 40)) if chance.random() < 0.6 else "")

    for number in range(count):
        script = ",".join(step() for _ in range(chance.choice((1, 2, 3, 6, 12))))
        if number % 2:
            for _ in range(chance.choice((1, 1, 2))):
                at = chance.randrange(len(script) + 1)
                what = chance.choice(("out", "in", "in", "over"))
                char = chance.choice("f:+,.=p0123456789-abrxy lt\t")
                script = (script[:at] + script[at + 1:] if what == "out" else
                          script[:at] + char + script[at + (what == "over"):])
        yield script


def scripts(seed, count):
    """[(the script, what has to come of it or None when only the two readers tell)]"""
    out = list(CASES)
    for path in sorted(glob.glob(os.path.join(scenario.SCENARIOS, "**", "*.txt"), recursive=True)):
        try:
            out.append((scenario.load(path)["script"], None))
        except (ValueError, KeyError, OSError) as error:
            print("not read: %s (%s)" % (os.path.relpath(path, REPO), error))
    import check_pads
    out += [(check["script"], None) for check in check_pads.CHECKS.values() if "script" in check]
    return out + [(script, None) for script in made_up(seed, count)]


def build(xemu):
    """Builds both readers: (the port's, xemu's)."""
    os.makedirs(OUT, exist_ok=True)
    vcvars = conformance.find_vcvars32()
    gcc = os.path.join(xemu_reference.LIBRARIES, "gcc.exe")
    if not vcvars or not os.path.exists(gcc):
        sys.exit("MSVC or MINGW64's gcc is not there")
    vcvars = os.path.join(os.path.dirname(vcvars), "vcvars64.bat")      # the port is a 64-bit program
    port, theirs = os.path.join(OUT, "scripts_port.exe"), os.path.join(OUT, "scripts_xemu.exe")
    for old in (port, theirs):
        if os.path.exists(old):
            os.remove(old)
    command = os.path.join(OUT, "build_port.cmd")
    with open(command, "w", encoding="ascii", newline="\r\n") as f:
        f.write('@call "%s" >nul\n@cl /nologo /W3 /O2 /I"%s" /I"%s" /I"%s" /I"%s" /I"%s" /Fo"%s\\\\" /Fe"%s" "%s"\n' % (
            vcvars, os.path.join(HERE, "alone"), os.path.join(TOOLKIT, "input"), os.path.join(TOOLKIT, "kernel"),
            TOOLKIT, os.path.join(REPO, "src"), OUT, port, os.path.join(HERE, "scripts_port.c")))
    environment = dict(os.environ, PATH=xemu_reference.LIBRARIES + os.pathsep + os.environ.get("PATH", ""))
    for what, argv, env in (("the port's", ["cmd", "/c", command], None),
                            ("xemu's", [gcc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-I", os.path.join(xemu, "ui"),
                                        "-o", theirs, os.path.join(HERE, "scripts_xemu.c")], environment)):
        done = subprocess.run(argv, capture_output=True, text=True, errors="replace", env=env)
        told = (done.stdout + done.stderr).strip()
        if told:
            print("building %s reader:\n%s" % (what, told))
        if done.returncode:
            sys.exit("%s reader did not build" % what)
    return port, theirs


def ask(exe, asked):
    """What a reader says of each script: [(OK, REFUSED or NONE, the rest)]."""
    lines = "".join("%d\t%s\t%s\n" % (i, script.encode("latin-1").hex(), ",".join(map(str, frames)))
                    for i, (script, frames) in enumerate(asked))
    env = dict(os.environ, PATH=xemu_reference.LIBRARIES + os.pathsep + os.environ.get("PATH", ""))
    done = subprocess.run([exe], input=lines, capture_output=True, text=True, encoding="latin-1", env=env,
                          timeout=300)
    if done.returncode:
        sys.exit("%s ended with %d" % (os.path.basename(exe), done.returncode))
    out = [line.split("\t", 2) for line in done.stdout.splitlines() if line]
    if [row[0] for row in out] != [str(i) for i in range(len(asked))]:
        sys.exit("%s answered %d of %d scripts" % (os.path.basename(exe), len(out), len(asked)))
    return [(row[1], row[2]) for row in out]


def wrong(script, expected, port, theirs):
    """What is wrong with what the two readers made of a script, or None; and what came of it."""
    if port[0] == "OK" and theirs[0] == "OK":
        got = PLAYED
        if port[1] != theirs[1]:
            pairs = list(zip(port[1].split(";"), theirs[1].split(";")))
            frame = next(i for i, (a, b) in enumerate(pairs) if a != b)
            return "at frame %d the port gives %s and xemu %s" % ((frames_of(script)[frame],) + pairs[frame]), got
        if only_the_ports(script):
            return "xemu plays a step that is the port's only", got
    elif port[0] == theirs[0] == "NONE":
        got = NONE
    elif port[0] == theirs[0] == "REFUSED":
        got = REFUSED
    elif port[0] == "OK" and theirs[0] == "REFUSED":
        got = NOT_XEMU
        if not only_the_ports(script):
            return "xemu refuses (%s) what the port plays" % theirs[1], got
        if "milliseconds" not in theirs[1] and "another pad" not in theirs[1]:
            return "xemu refuses it without saying why: %s" % theirs[1], got
    else:
        return "the port says %s and xemu %s" % (port[0], theirs[0]), None
    if expected not in (None, got):
        return "it should be: %s; it is: %s" % (expected, got), got
    # (what xemu plays may be left out before it is run, but never the other way round)
    if theirs[0] != "OK" and xemu_reference.unplayable(script, 2) is None:
        return "xemu_reference.py would run it, and xemu's reader says %s" % theirs[0], got
    return None, got


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xemu", default=os.path.join(os.path.dirname(REPO), "xemu"), help="the xemu checkout")
    ap.add_argument("--seed", type=int, default=1, help="another one makes other scripts at random")
    ap.add_argument("--count", type=int, default=4000, help="how many of those (4000)")
    args = ap.parse_args()
    port, theirs = build(args.xemu)
    listed = scripts(args.seed, args.count)
    asked = [(script, frames_of(script)) for script, _ in listed]
    of_port, of_theirs = ask(port, asked), ask(theirs, asked)
    failed, counts, frames, cautious = 0, {}, 0, 0
    for (script, expected), (_, looked), mine, other in zip(listed, asked, of_port, of_theirs):
        why, got = wrong(script, expected, mine, other)
        counts[got] = counts.get(got, 0) + 1
        frames += len(looked) if got == PLAYED else 0
        cautious += got == PLAYED and xemu_reference.unplayable(script, 2) is not None
        if why:
            failed += 1
            if failed <= 20:
                print("%r: %s" % (script[:200], why))
    print("%d scripts (%d listed, the rest made at random with seed %d): %s" % (
        len(listed), len(CASES), args.seed, ", ".join("%d %s" % (n, what) for what, n in counts.items())))
    print("%d frames compared, all 22 bytes of each; xemu_reference.py leaves out %d of those xemu plays; "
          "%d wrong" % (frames, cautious, failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
