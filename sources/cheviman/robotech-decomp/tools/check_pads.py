"""
Name:        check_pads.py
Description: checks which of the host's pads the game finds, the match two of them play, and what the
             game reads from the pads a script plays
Version:     0.2.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

No scenario can see the host's pads: a script plays its own, whatever is plugged in. This runs the
build's own executable, copied beside a stand-in for Windows' XInput (tests/pads/xinput1_4.c) that has the
pads each check says, and follows the pads' handles in the game's memory (vcPadHandles: what it opened,
and 0 where nothing is open). Most end at the menu; three go on to a versus match, which the menu has only
with two pads. Two look at a frame of it, with the vertex programs on the CPU and on the GPU: the black
line the game draws between the players' halves of the screen has to be the one there is, and in its
place. The other one has the second pad put in while the game runs, and its rumble has to reach Windows.

The ones named script_ are of the scripts (ROBOTECH_PAD_SCRIPT, src/input_bridge.c): the pads they have,
what the game makes of their buttons and sticks (vcPads) and when, with the stand-in's pads pressed all
along, which the game must not see; and scripts with a step that is none, which have to end the game.

    py -3 tools/check_pads.py                  # every check, on the build's executable
    py -3 tools/check_pads.py --exe FILE       # on another one (the build before a change)

The stand-in is built with the game, into build/tests/, never beside its executable. Like a scenario with
"movies no", the runs take a copy of the game without its movies (analysis/game_nomovies, made from game/
the first time), and like any scenario they have to run alone. What each wrote stays in
analysis/pads/NAME/.
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

import scenario
import symbols

REPO = scenario.REPO
STAND_IN = os.path.join(REPO, "build", "tests", "xinput1_4.dll")    # CMakeLists.txt, xinput_stand_in
RUNS = os.path.join(REPO, "analysis", "pads")
FRAMES = 1500
HANDLE = 0x58490000     # src/input_bridge.c's HANDLE_BASE: a pad's handle is this and its port

ONE, TWO, OUT = [[0, 1], [0], [0], [0]], [[0, 1], [0, 1], [0], [0]], [[0, 1], [0, 1, 0], [0], [0]]

# From the menu to a match in versus mode's first level: New Game, down to Versus Mode, the level, the first
# player's Veritech; the second player's, with the second pad; the match's options, and the start
VERSUS = "0:150:a,0:400:down,0:450:a,0:600:a,0:750:a,1:930:a,0:1050:a,1:1100:a,0:1200:a,1:1250:a"
VERSUS_FRAMES = 3000        # some 450 of the match
VERSUS_PICTURE = 2990       # the frame of it looked at
# Its rows that are black from side to side, the first and the last: the line, five rows of each half. Each
# player's view draws it whole, cut to its half. With the vertices already on the screen taken to the
# viewport once more there were two, 117 to 119 and 360 and 361 (the fix of 30-11-2026)
LINE = [(235, 244)]

# What the game makes of an axis (vcPadRead, vcPadCalibrate, vcPadUpdate): the byte (value + 0x8000) >> 8,
# less 128, times 0.007874016 and never under -1. An axis under 10000 of 32767 is 0 until its stick has
# reached both ends of both axes. A script's 100 is 32767, its -100 -32768, and 50 and -50 half of each
FULL, HALF, LESS_HALF, NONE = 1.0, 63 * 0.007874016, -64 * 0.007874016, 0.0
# The sticks' own buttons go through the axes' loop too (vcPadUpdate's first one takes six controls, "mov
# ebp, 6" at 0x0011155D), but only the four axes are given the centre, 0x80, before the pad is read: let
# go, theirs is the byte 0, which is -1. That is so from the first read on; before it, like all, they are 0
AT_REST = {"left_thumb": -FULL, "right_thumb": -FULL}
# how many frames late the game may see a step begin or end: it reads the pads every other frame in the menu
LATE = 3
# the stand-in's pads, pressed from its first read of pad 0 to past the end of any of these runs
HELD = "0:0:b+sleft:100000,1:0:x+sup:100000,2:0:y:100000"

# name: the stand-in's pads (HOST_PADS); the steps each port's handle has to take, 1 open and 0 not, the
# first the one it starts with; and, where it has them, a pad script of the port's, the stand-in's presses
# (HOST_PADS_SCRIPT), settings of the port's, how many frames it runs, the players its level has to have
# (PlayerCount), the black rows its frame VERSUS_PICTURE has to have, what the stand-in has to tell (a
# regular expression), and what the game has to make of the pads' controls: for a port and a field of
# vcPad, which starts at 0 and goes to what it is at rest (AT_REST) with the first read, each frame it
# changes at after that, up to LATE late, and what to. A check with "refused" is of a script that ends the
# game: what it has to say of it
CHECKS = {
    "none":           {"pads": "", "handles": ONE},
    "one":            {"pads": "0", "handles": ONE},
    "two":            {"pads": "0,1", "handles": TWO},
    "four":           {"pads": "0,1,2,3", "handles": [[0, 1]] * 4},
    "second_only":    {"pads": "2", "handles": [[0, 1], [0], [0, 1], [0]]},
    # put in while the game runs, and taken out again
    "put_in":         {"pads": "0,1@400", "handles": TWO},
    "taken_out":      {"pads": "0,1@300-500", "handles": OUT},
    "there_then_out": {"pads": "0,1@0-400", "handles": OUT},
    # a run nobody plays has only the pad its script presses, whatever is plugged in
    "scripted":       {"pads": "0,1", "handles": ONE, "script": "f900:a"},
    # the pads of a script are port 0's and the ones it names, with nothing plugged in or with other pads
    "script_pads":    {"pads": "", "handles": [[0, 1], [0, 1], [0], [0, 1]], "script": "f1200:p1.lthumb,f1200:p3.rthumb"},
    "script_others":  {"pads": "0,1,2", "handles": [[0, 1], [0], [0], [0, 1]], "script": "f1200:p3.rthumb",
                       "press": HELD},
    "script_sticks":  {"pads": "0,1,2", "handles": TWO, "press": HELD,
                       "script": "f600:lx=20:60,f700:lx=100+ly=-100:60,f800:lx=50+rx=-50:60,"
                                 "f900:p1.rx=-100+ry=100:60,f1000:p1.ly=-50:60,"
                                 "f1100:lx=100:60,f1130:lx=-100:60",
                       "values": {(0, "left_x"): [(700, FULL), (760, NONE), (800, HALF), (860, NONE),
                                                  (1100, FULL), (1130, -FULL), (1190, NONE)],
                                  (0, "left_y"): [(700, -FULL), (760, NONE)],
                                  (0, "right_x"): [(800, LESS_HALF), (860, NONE)],
                                  (0, "right_y"): [],
                                  (1, "left_x"): [],
                                  (1, "left_y"): [(1000, LESS_HALF), (1060, NONE)],
                                  (1, "right_x"): [(900, -FULL), (960, NONE)],
                                  (1, "right_y"): [(900, FULL), (960, NONE)]}},
    "script_buttons": {"pads": "0,1,2", "handles": TWO, "press": HELD,
                       "script": "f700:lthumb:60,f800:p1.rthumb+white:60,f900:p1.black:60,f1000:rt:60",
                       "values": {(0, "left_thumb"): [(700, FULL), (760, -FULL)],
                                  (0, "right_trigger"): [(1000, FULL), (1060, NONE)],
                                  (0, "b"): [], (0, "white"): [],
                                  (1, "right_thumb"): [(800, FULL), (860, -FULL)],
                                  (1, "white"): [(800, FULL), (860, NONE)],
                                  (1, "black"): [(900, FULL), (960, NONE)],
                                  (1, "left_thumb"): [], (1, "x"): []}},
    "script_control": {"pads": "0", "script": "f900:a,f960:jump", "refused": "not a step: f960:jump"},
    "script_percent": {"pads": "0", "script": "f900:lx=101", "refused": "not a step: f900:lx=101"},
    "script_number":  {"pads": "0", "script": "f900:lx=", "refused": "not a step: f900:lx="},
    "script_port":    {"pads": "0", "script": "f900:p4.a", "refused": "not a step: f900:p4.a"},
    "script_hold":    {"pads": "0", "script": "f900:a:long", "refused": "not a step: f900:a:long"},
    "script_time":    {"pads": "0", "script": "soon:a", "refused": "not a step: soon:a"},
    "script_empty":   {"pads": "0", "script": "f900:a+", "refused": "not a step: f900:a+"},
    "versus":         {"pads": "0,1", "handles": TWO, "press": VERSUS, "frames": VERSUS_FRAMES, "players": 2,
                       "line": LINE},
    "versus_gpu":     {"pads": "0,1", "handles": TWO, "press": VERSUS, "frames": VERSUS_FRAMES, "players": 2,
                       "line": LINE, "settings": {"ROBOTECH_VP_GPU": "1"}},
    # the game asks whether a pad has motors only when it is put in while it runs, and sets them as it loads
    # a level (that call of Windows' came back to the port's own XInputSetState, without end: 30-11-2026)
    "rumble":         {"pads": "0,1@100", "handles": TWO, "press": VERSUS, "frames": VERSUS_FRAMES, "players": 2,
                       "told": r"(?m)^read \d+: pad 1 motors [1-9]\d* \d+$"},
}


def start(exe, name, pads, script=None, frames=FRAMES, more=None):
    """Runs a copy of 'exe' beside the stand-in, with 'pads' (HOST_PADS): (its folder, its exit code or None,
    what it wrote to stderr)."""
    out = os.path.join(RUNS, name)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "saves"))
    shutil.copy2(exe, out)
    shutil.copy2(STAND_IN, out)
    env = {key: value for key, value in os.environ.items() if not key.startswith(("ROBOTECH_", "HOST_PADS"))}
    env.update({
        "HOST_PADS": pads,
        "HOST_PADS_LOG": os.path.join(out, "pads.txt"),
        "ROBOTECH_VIRTUAL_CLOCK": "1",
        "ROBOTECH_EXIT_FRAME": str(frames),
        "ROBOTECH_GAME_DIR": scenario.game_dir("no"),
        "ROBOTECH_SAVE_DIR": os.path.join(out, "saves"),
        "ROBOTECH_FIXES": "0",
        "RECOMP_WATCHDOG_SECS": str(frames // 60 * 3 + 60),
    })
    if script:
        env["ROBOTECH_PAD_SCRIPT"] = script
    env.update(more or {})
    log = os.path.join(out, "stderr.txt")
    with open(log, "w") as err:
        try:
            code = subprocess.run([os.path.join(out, os.path.basename(exe))], cwd=REPO, env=env,
                                  stdout=subprocess.DEVNULL, stderr=err, timeout=frames // 60 * 4 + 120).returncode
        except subprocess.TimeoutExpired:
            code = None
    return out, code, open(log, encoding="utf-8", errors="replace").read()


def black_rows(path):
    """The runs of a frame's rows that are black from side to side, [(first, last)], of a 24-bit BMP of the
    port's (its rows from the bottom up)."""
    data = open(path, "rb").read()
    start_at, = struct.unpack_from("<I", data, 10)
    width, height = struct.unpack_from("<ii", data, 18)
    pitch = (width * 3 + 3) & ~3
    runs = []
    for row in range(height):
        at = start_at + (height - 1 - row) * pitch
        if not any(data[at:at + width * 3]):
            if runs and runs[-1][1] == row - 1:
                runs[-1] = (runs[-1][0], row)
            else:
                runs.append((row, row))
    return runs


def wrong_value(changes, wanted, rest):
    """What is wrong with the values a control took, or None: 'changes' are the frames the game's word
    changed at and what to, the first the one it started with, 'wanted' what CHECKS says and 'rest' what
    the control is let go."""
    if not changes or changes[0][1] != 0.0:
        return "it started as %s" % (changes[0][1] if changes else "nothing")
    found = changes[1:]
    told = ", ".join("%.3f at %d" % (value, frame) for frame, value in found) or "nothing"
    if rest:
        if not found or found[0][1] != rest or (wanted and found[0][0] >= wanted[0][0]):
            return "it went %s, not to its rest, %.3f, with the first read" % (told, rest)
        found = found[1:]
    if len(found) != len(wanted):
        return "it went %s, not through %d changes" % (told, len(wanted))
    for (frame, value), (at, expected) in zip(found, wanted):
        if not at <= frame <= at + LATE or abs(value - expected) > 0.0005:
            return "it went %s, not %.3f at %d" % (told, expected, at)
    return None


def check(exe, name):
    """What is wrong with a check, or None."""
    it = CHECKS[name]
    if "refused" in it:
        _, code, log = start(exe, name, it["pads"], it["script"])
        if code != 2:
            return "exit code %s, not 2" % code
        return None if "[INPUT] pad script: %s\n" % it["refused"] in log else "it does not say: " + it["refused"]
    sym = symbols.load()
    addresses = {var["name"]: address for address, var in sym["vars"].items()}
    base, players = addresses["vcPadHandles"], addresses["PlayerCount"]
    pad = sym["structs"]["vcPad"]
    offsets = {field["name"]: field["offset"] for field in pad["fields"]}
    controls = {addresses["vcPads"] + port * pad["size"] + offsets[field]: (port, field)
                for port, field in it.get("values", {})}
    values = {control: [] for control in controls.values()}
    watching = [base + 4 * port for port in range(4)] + [players] + sorted(controls)
    if len(watching) > 16:      # (ROBOTECH_WATCH leaves out any more)
        return "it watches %d words, and the port 16" % len(watching)
    watched = ",".join("%X" % address for address in watching)
    more = {"ROBOTECH_WATCH": watched, "HOST_PADS_SCRIPT": it.get("press", "")}
    more.update(it.get("settings", {}))
    if "line" in it:        # (its first frame is dumped too)
        more.update({"ROBOTECH_D3D11_DUMP": os.path.join(RUNS, name, "f"),
                     "ROBOTECH_D3D11_DUMP_EVERY": str(VERSUS_PICTURE)})
    out, code, log = start(exe, name, it["pads"], it.get("script"), it.get("frames", FRAMES), more)
    ended = scenario.how_it_ended(code, log)
    if ended:
        return ended
    steps, most = [[] for _ in range(4)], 0
    for frame, address, value in re.findall(r"(?m)^\[WATCH\] frame (\d+) 0x([0-9A-F]{8}) = 0x([0-9A-F]{8})$", log):
        address, value = int(address, 16), int(value, 16)
        if address in controls:
            values[controls[address]].append((int(frame), struct.unpack("<f", struct.pack("<I", value))[0]))
            continue
        if address == players:
            most = max(most, value)
            continue
        port = (address - base) // 4
        if value not in (0, HANDLE | port):
            return "port %d has the handle %08X" % (port, value)
        steps[port].append(int(value != 0))
    # the first value is the one of the first frame shown: where the pads are opened before it, there is no 0
    steps = [([0] if found[:1] == [1] else []) + found for found in steps]
    if steps != it["handles"]:
        return "the ports' handles went %s, not %s (1 open, 0 not)" % (steps, it["handles"])
    for (port, field), changes in values.items():
        wrong = wrong_value(changes, it["values"][port, field], AT_REST.get(field, NONE))
        if wrong:
            return "port %d's %s: %s" % (port, field, wrong)
    if "players" in it and most != it["players"]:
        return "the level had %d players at most, not %d" % (most, it["players"])
    pads_log = os.path.join(out, "pads.txt")
    told = open(pads_log, encoding="utf-8").read() if os.path.exists(pads_log) else ""
    if "told" in it and not re.search(it["told"], told):
        return "nothing in pads.txt as %s" % it["told"]
    if "line" in it:
        picture = os.path.join(out, "f%05d.bmp" % VERSUS_PICTURE)
        if not os.path.exists(picture):
            return "no picture of frame %d" % VERSUS_PICTURE
        found = black_rows(picture)
        if found != it["line"]:
            return "the rows black from side to side are %s, not %s" % (found, it["line"])
    if it.get("settings", {}).get("ROBOTECH_VP_GPU") == "1" and " on the GPU, " not in log:
        return "no vertex program was drawn on the GPU"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="checks to make (all by default): " + ", ".join(CHECKS))
    ap.add_argument("--exe", default=scenario.EXE, help="the executable (default: the build's)")
    args = ap.parse_args()
    unknown = [name for name in args.names if name not in CHECKS]
    if unknown:
        ap.error("no such check: " + ", ".join(unknown))
    for needed in (args.exe, STAND_IN):
        if not os.path.exists(needed):
            sys.exit("no build at %s" % os.path.relpath(needed, REPO))
    failed = 0
    for name in args.names or CHECKS:
        why = check(os.path.abspath(args.exe), name)
        print("%-15s %s" % (name, why or "as it has to be"), flush=True)
        failed += why is not None
    print("%d of %d checks failed" % (failed, len(args.names or CHECKS)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
