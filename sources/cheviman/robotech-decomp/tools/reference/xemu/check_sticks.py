"""
Name:        check_sticks.py
Description: checks in the game that the port and xemu hand it the same pad, on the same frames
Version:     0.1.0
Created:     01-12-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

check_scripts.py compares the two readers of pad scripts without the game. This runs the game in both with
one script of sticks, their buttons and the others, overlapping, and follows what the game itself makes of
the pad (its vcPads, which vcPadUpdate fills from XInputGetState's answer) with the same words watched in
both (ROBOTECH_WATCH and XEMU_REFERENCE_WATCH). Every change of every word has to be the same one, at the
same frame. **The pad's handle is told apart**: which one it is is each program's own, and so is when the
game gets it. Finding and opening the pad is not answered by a hook, but by xemu's USB, and takes it some
30 frames, where the port's is there at once (frame 34 and 3, 01-12-2026). So each has to open it once,
before the script's first step, and keep it; when is told, not compared. Some are also set against what the original's code gives them, as tools/check_pads.py has them:
100% is 1.0, -100% is -1.0, 50% is 63 steps of 0.007874016 and -50% is 64. An axis under 10000 of 32767 is
0 until its stick has reached both ends of both axes, so the stick of 20% at the start is 0, and the one at
the end is not.

It also runs a script each of the two has to refuse (a pad other than the first, in xemu; a control that is
none, in both), which has to end at once with exit code 2, having said why and presented nothing.

    py -3 tools/reference/xemu/check_sticks.py [--port FILE]    # the port's executable: the build's

It runs the game and xemu: nothing else that uses the GPU may run meanwhile. What each wrote stays in
analysis/xemu_compare/sticks/DATE_PID/.
"""
import argparse
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import check_pads
import scenario
import symbols
import xemu_reference as xr

FRAMES = 1500
SCRIPT = ("f600:lx=20:60,f700:lx=100+ly=-100:60,f780:lx=-100+ly=100:60,f860:lx=50+rx=-50+lthumb:60,"
          "f940:rx=100+ry=100:40,f960:rx=-100+rthumb:40,f1020:ly=100+a:40,f1040:ly=-50+b:40,f1100:p0.lx=-50,"
          "f1150:lx=0:40,f1160:lx=100:10,f1250:lx=20+ry=-20:60,f1350:white+black+lt+rt+x+y:30")
FIELDS = ["left_x", "left_y", "right_x", "right_y", "left_thumb", "right_thumb", "a", "b", "white", "black",
          "left_trigger", "right_trigger"]
FULL, HALF, LESS_HALF = check_pads.FULL, check_pads.HALF, check_pads.LESS_HALF
# some of what the game has to make of them: (a field, the frame a step begins or ends at, its value)
WANTED = [("left_x", 600, None), ("left_x", 700, FULL), ("left_y", 700, -FULL), ("left_x", 760, 0.0),
          ("left_x", 780, -FULL), ("left_y", 780, FULL), ("left_x", 860, HALF), ("right_x", 860, LESS_HALF),
          ("left_thumb", 860, FULL), ("left_thumb", 920, -FULL), ("right_x", 940, FULL), ("right_y", 940, FULL),
          ("right_x", 960, -FULL), ("right_thumb", 960, FULL), ("right_y", 980, 0.0), ("left_y", 1020, FULL),
          ("left_y", 1040, LESS_HALF), ("a", 1020, FULL), ("b", 1040, FULL), ("left_x", 1100, LESS_HALF),
          ("left_x", 1109, 0.0), ("left_x", 1160, FULL), ("left_x", 1170, 0.0), ("white", 1350, FULL),
          ("black", 1350, FULL), ("left_trigger", 1350, FULL), ("right_trigger", 1350, FULL)]
LATE = check_pads.LATE


def words():
    """{each word watched, as its log has it: what it is}"""
    sym = symbols.load()
    at = {var["name"]: address for address, var in sym["vars"].items()}
    offsets = {field["name"]: field["offset"] for field in sym["structs"]["vcPad"]["fields"]}
    out = {"0x%08X" % at["vcPadHandles"]: "handle"}
    out.update({"0x%08X" % (at["vcPads"] + offsets[field]): field for field in FIELDS})
    return out


def changes(log, watched):
    """{a word: [(the frame, its value in hexadecimal or none)]}"""
    out = {what: [] for what in watched.values()}
    for frame, word, value in re.findall(r"(?m)^\[WATCH\] frame (\d+) (\S+) = (none|0x[0-9A-F]{8})\s*$", log):
        if int(frame) < FRAMES:         # (xemu goes on for a frame or two as it leaves, and the port does not)
            out[watched[word]].append((int(frame), value))
    return out


def value_of(text):
    return struct.unpack("<f", struct.pack("<I", int(text, 16)))[0]


def run_port(exe, folder, script, watched):
    """(its exit code or None, its stderr)"""
    os.makedirs(os.path.join(folder, "saves"))
    env = {key: value for key, value in os.environ.items() if not key.startswith("ROBOTECH_")}
    env.update({"ROBOTECH_VIRTUAL_CLOCK": "1", "ROBOTECH_EXIT_FRAME": str(FRAMES),
                "ROBOTECH_GAME_DIR": scenario.game_dir("no"), "ROBOTECH_SAVE_DIR": os.path.join(folder, "saves"),
                "ROBOTECH_FIXES": "0", "RECOMP_WATCHDOG_SECS": "120", "ROBOTECH_PAD_SCRIPT": script,
                "ROBOTECH_WATCH": ",".join(word[2:] for word in watched)})
    path = os.path.join(folder, "stderr.txt")
    with open(path, "w") as err:
        try:
            code = subprocess.run([exe], cwd=scenario.REPO, env=env, stdout=subprocess.DEVNULL, stderr=err,
                                  timeout=240).returncode
        except subprocess.TimeoutExpired:
            code = None
    with open(path, encoding="utf-8", errors="replace") as f:
        return code, f.read()


def run_xemu(folder, script, watched):
    """(its exit code or None, its reference.log and stderr)"""
    known = xr.environment
    xr.environment = lambda: dict(known(), XEMU_REFERENCE_WATCH=",".join(word[2:] for word in watched))
    sc = {"script": script, "frames": FRAMES, "dump": FRAMES, "movies": "no"}
    try:
        code, _ = xr.run_xemu(folder, sc, {"hooks": xr.hooks()})
    finally:
        xr.environment = known
    logs = []
    for name in ("reference.log", "stderr.txt"):
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                logs.append(f.read())
        except OSError:
            logs.append("")
    return code, logs


def played(port_exe, top, watched):
    """What is wrong when both play the script, one line each."""
    code, port_log = run_port(port_exe, os.path.join(top, "port"), SCRIPT, watched)
    wrong = ["the port: " + why for why in (scenario.how_it_ended(code, port_log),) if why]
    code, (xemu_log, _) = run_xemu(os.path.join(top, "xemu"), SCRIPT, watched)
    wrong += ["xemu: " + why for why in xr.xemu_end_faults(
        code, xemu_log, {"frames": FRAMES, "dump": FRAMES})]
    ours, theirs = changes(port_log, watched), changes(xemu_log, watched)
    first_step = min(int(frame) for frame in re.findall(r"(?:^|,)f([0-9]+):", SCRIPT))
    for what in watched.values():
        if not ours[what]:
            wrong.append("%s: nothing is told of it in the port's log" % what)
        elif what == "handle":
            for side, found in (("the port", ours[what]), ("xemu", theirs[what])):
                opened = [frame for frame, value in found if value not in ("0x00000000", "none")]
                if len(found) != 2 or found[0][1] != "0x00000000" or len(opened) != 1 or opened[0] >= first_step:
                    wrong.append("handle: %s goes through %s, and not from none to one before frame %d" % (
                        side, found, first_step))
                else:
                    print("%s opens the pad at frame %d (told, not compared)" % (side, opened[0]))
        elif ours[what] != theirs[what]:
            first = next((pair for pair in zip(ours[what] + [None], theirs[what] + [None]) if pair[0] != pair[1]),
                         (len(ours[what]), len(theirs[what])))
            wrong.append("%s: %d changes in the port and %d in xemu; the first apart %s" % (
                what, len(ours[what]), len(theirs[what]), first))
    for what, at, value in WANTED:
        before = [v for f, v in ours[what] if f < at]
        found = [(f, value_of(v)) for f, v in ours[what] if at <= f <= at + LATE]
        if value is None:       # a small push, under the 10000 an axis needs at the start: nothing changes
            if found:
                wrong.append("%s at %d: it went to %s, and should not change" % (what, at, found))
        elif not found or abs(found[-1][1] - value) > 0.0005 or not before:
            wrong.append("%s at %d: %s, not %.4f" % (what, at, found or "no change", value))
    total = sum(len(found) for found in ours.values())
    print("%d words, %d changes in the port and %d in xemu, %d of them set against the original's code" % (
        len(watched), total, sum(len(found) for found in theirs.values()), len(WANTED)))
    pads = re.findall(r"(?m)^frame (\d+): pad (\d+) ([0-9a-f]{36})$", xemu_log)
    print("xemu told the game another pad %d times" % len(pads))
    return wrong


def refused(port_exe, top, watched):
    """What is wrong when a script has to be refused, one line each."""
    wrong = []
    for number, (script, by_port, reason) in enumerate((
            ("f600:a,f700:p1.lx=100", False, "of another pad"), ("f600:a,900:b", False, "in milliseconds"),
            ("f600:a,f700:jump", True, "not a step"), ("f600:lx=101", True, "not a step"))):
        code, (log, err) = run_xemu(os.path.join(top, "xemu_refuses_%d" % number), script, watched)
        # (the program says it twice: to whoever ran it, and in its log)
        if code != 2 or reason not in log or reason not in err or "dumped" in log or "first present" in log:
            wrong.append("xemu and %r: exit code %s, %r" % (script, code, log[-300:]))
        if by_port:
            code, log = run_port(port_exe, os.path.join(top, "port_refuses_%d" % number), script, watched)
            if code != 2 or "[INPUT] pad script: " not in log:
                wrong.append("the port and %r: exit code %s" % (script, code))
    return wrong


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=scenario.EXE, help="the port's executable (the build's)")
    args = ap.parse_args()
    plays = xr.script_format(xr.XEMU)
    if plays != 2:
        sys.exit("%s does not play sticks: %s" % (xr.XEMU, plays))
    watched = words()
    top = os.path.join(xr.SETS, "sticks", xr.stamp())
    os.makedirs(top)
    print("xemu %s, the port %s (%s)" % (xr.file_hash(xr.XEMU)[:12], xr.file_hash(args.port)[:12],
                                          os.path.relpath(top, xr.REPO)), flush=True)
    wrong = played(os.path.abspath(args.port), top, watched) + refused(os.path.abspath(args.port), top, watched)
    for why in wrong:
        print("WRONG  " + why)
    print("%d wrong" % len(wrong))
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
