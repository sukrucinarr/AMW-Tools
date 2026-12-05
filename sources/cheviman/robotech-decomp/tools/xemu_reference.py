"""
Name:        xemu_reference.py
Description: runs a scenario on the original game in xemu, the reference the port's frames are set against
Version:     0.6.0
Created:     27-10-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

The port's scenarios (tests/scenarios/NAME.txt, tools/scenario.py) compare its frames with frames an
earlier build of its own wrote: that tells whether anything changed. This runs the same scenario on the
original XBE in xemu, built with the reference hooks of tools/reference/xemu (built in MSYS2's MINGW64; a
pad script by the frames the game presents, a frame dumped every so many, an exit frame), as MAME is the
reference of an arcade game's port, and that tells how close the port is to the game. xemu is an emulator:
a frame the same as its is not proof of what a console shows.

Each frame of the port's is set against xemu's of the same number by tools/picture_compare.py: the mean of
the whole picture, which a scenario's `original` line is the most of, and, in each small area, the mean,
what is left once edges may be a pixel off and how much lighter or darker a channel is, each with what the
area's texture allows. One frame over any of them fails the scenario, and an image shows where they differ
(analysis/xemu_compare/NAME_fNNNNN.png).

**A set of frames is compared only when it is whole and current.** Each run, of xemu's and of the port's,
has a folder of its own, which no other run writes in. It is kept as a set, with a record of it (set.json),
only if:

- the program ended by itself with exit code 0, and its log says it reached the last frame: for xemu "frame
  N flipped, M presented: leaving", for the port what tools/scenario.py asks
- it did what the scenario's expect lines say, on both sides: on xemu by the same words, watched with the same
  frames (XEMU_REFERENCE_WATCH). Where the original does not, nothing shows that the two played the same
  thing: it is not a set, so it is not compared, and it says nothing against the port
- it has exactly the frames there have to be (xemu dumps its exit frame too, and the port does not: that one
  has to be there, and is not compared), each whole, of its size (1280 x 480 and 640 x 480) and written
  since the run began
- what made it was the same when the run ended as when it began

A run that is not stays in analysis/xemu_compare/failed, and never takes the place of a set that is. The
newest set is the one compared, and only if what made it is what there is now: what of the scenario changes
its run (RUN_VALUES: its whole script, frames, dump, movies, saves, fixes and disk, whose files count too),
and not its comments, expect or records lines or its limits, by a rule with a number (SCENARIO_RULE), so
that a set made by another is refused; for xemu, its executable, the pad scripts it plays, the patch, the
hooks, the clock's epoch, the disc image, its settings, the boot ROM, the BIOS, the EEPROM and the hard
disk image; for the port, its executable, the XBE and the fixes. Each frame has to be as it was recorded,
too. The patch's hash says which one the project had, not that the executable was built from it
(tools/reference/xemu/README.md has how to check that).

The sets of 27 and 28-10-2026 in analysis/reference have no record of what made them. They are of unknown
source: never written over, and never compared as a result.

The scenarios run the port on a clock tied to the frames (ROBOTECH_VIRTUAL_CLOCK, src/clock_bridge.c),
its pad answered at XInputGetState (src/input_bridge.c); on the console the game's clock goes on while it
loads, and its pad comes over USB. So xemu is handed the same functions the port replaces (HOOKS, by
their names in symbols.txt) and answers them as the port does: the frames are the game's presents, and
what the game times, and the pad script, land on the same frames in both.

Which scripts xemu plays is up to the executable, and it is the one to say it. One built from a patch before
01-12-2026 plays the first pad's buttons but its sticks', and passes over anything else without a word. A
later one ("pad script 2") plays the first pad whole, its sticks and their buttons too, and ends with an
error at anything else. Each has its mark in the file, which an older one lacks, and it is looked for first:
an older one is never run to be asked, since it would open its window and save the user's settings. One
with the mark is then asked (-reference_format), and what it says has to be the same. Neither plays the
other pads (p1 to p3), which need a second pad in xemu, nor steps in milliseconds; and a scenario with no
step at all would have the port read the host's pads. A scenario with anything the executable here does
not play is not run nor compared: it fails when it has an `original` line or is asked for by its name, and
is left out, saying so, when all of them are run. tools/reference/xemu/check_scripts.py checks that the
two programs, and this, read the scripts alike.

    py -3 tools/xemu_reference.py                      # every scenario
    py -3 tools/xemu_reference.py menu                 # one: xemu's frames, the port's unless they are
                                                       # there and current, and the two compared
    py -3 tools/xemu_reference.py menu --only port     # the port's frames alone are made again (or
                                                       # --only original), and the two compared
    py -3 tools/xemu_reference.py menu --compare-only  # nothing is run: only the sets that are there
    py -3 tools/xemu_reference.py menu --script f9:a   # try another script on xemu: never a set

What xemu needs that is the console's (its MCPX boot ROM, a BIOS and a hard disk image) is the user's
own, in XEMU_FILES (../xemu-files by default: mcpx/mcpx_1.0.bin, bios/*.bin, hdd/xbox_hdd.qcow2 and
eeprom.bin); the game is a disc image made from game/ (tools/make_xiso.py), without its movies when the
scenario runs without them. None of it is written. The hard disk is QEMU's -snapshot's: every run starts
from the same one, and its hash is taken before and after each. The EEPROM is copied to the run's folder:
xemu makes one with random keys where there is none, so that each run had its own. Nor is the driver
of the graphics card told anything: by itself, xemu saves a profile of its own in NVIDIA's each time it
starts (setup_nvidia_profile). The frames, the records and the images need numpy (picture_compare.py).
"""
import argparse
import datetime
import functools
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import stat
import sys
import time

import picture_compare
import scenario
import symbols

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = os.environ.get("XEMU_FILES", os.path.join(os.path.dirname(REPO), "xemu-files"))
XEMU = os.environ.get("XEMU_EXE", os.path.join(os.path.dirname(REPO), "xemu", "build", "qemu-system-i386.exe"))
# the libraries a build of xemu in MSYS2 links (MINGW64), where MSYS2 is on any drive
LIBRARIES = os.environ.get("XEMU_LIBRARIES") or next(
    (path for path in ("%s:/msys64/mingw64/bin" % drive for drive in "CDEFGH") if os.path.isdir(path)), "")
# and the one xemu builds itself (subprojects/slirp): beside it, or beside the executable
SLIRP = os.environ.get("XEMU_SLIRP", os.path.join(os.path.dirname(XEMU), "subprojects", "slirp"))
PATCH = os.path.join(REPO, "tools", "reference", "xemu", "xemu-reference.patch")
OLD_RUNS = os.path.join(REPO, "analysis", "reference")      # of unknown source: never written
SETS = os.path.join(REPO, "analysis", "xemu_compare")
SIDES = ("original", "port")
SIZES = {"original": (1280, 480), "port": (640, 480)}
# the functions the port replaces, answered in xemu as it answers them (xemu-reference.c)
HOOKS = {"swap": "D3DDevice_Swap", "counter": "xapi_QueryPerformanceCounter", "ticks": "xapi_GetTickCount",
         "date": "xapi_GetSystemTimeAsFileTime", "pad": "xapi_XInputGetState"}
# how an xemu tells which pad scripts it plays (XEMU_REFERENCE_SCRIPT_FORMAT, xemu-reference-script.h), and
# what the steps of each are. Keep them, and how many there is room for, as the readers have them; where they
# take an odd number (spaces before a percentage), these do not
MARK = "xemu-reference format: pad script "
BUTTON = "(?:up|down|left|right|start|back|a|b|x|y|black|white|lt|rt)"
CONTROL = r"(?:%s|[lr]thumb|[lr][xy]=-?0*(?:100|[0-9]{1,2}))" % BUTTON
STEP = {1: re.compile(r"f[0-9]+:%s(?:\+%s)*(?::[0-9]+)?" % (BUTTON, BUTTON)),
        2: re.compile(r"f[0-9]+:(?:p0\.)?%s(?:\+%s)*(?::[0-9]+)?" % (CONTROL, CONTROL))}
PLAYS = {1: "the first pad's buttons by the frame, but for its sticks'", 2: "the first pad by the frame"}
STEPS = 512
# what of a scenario (scenario.load()) changes its run. A set made by the rule of another number is never
# taken as one of this: 1 was the hash of the scenario's whole file, with its comments and its limits
SCENARIO_RULE = 2
RUN_VALUES = ("script", "frames", "dump", "movies", "saves", "fixes", "disk")
EPOCH = 1028587044      # the XBE's build date, 2002-08-05 22:37:24 UTC: the port's virtual date
CONFIG = """[general]
show_welcome = false
skip_boot_anim = true

[input.bindings]
port1_driver = 'usb-xbox-gamepad'
port1 = 'keyboard'

[display]
renderer = 'OPENGL'
setup_nvidia_profile = false

[display.quality]
surface_scale = 1

[sys.files]
bootrom_path = '{mcpx}'
flashrom_path = '{bios}'
eeprom_path = '{eeprom}'
hdd_path = '{hdd}'
dvd_path = '{dvd}'
"""


def text_hash(text):
    """The hash of a text whatever its line ends are (a checkout may change them)."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def text_file_hash(path):
    with open(path, encoding="utf-8", newline="") as f:
        return text_hash(f.read())


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@functools.lru_cache(maxsize=None)
def known_hash(path, size, changed):
    """A big file's hash, taken again only when its size or its date is another (the disc images)."""
    return file_hash(path)


def disc(movies):
    """The disc image of the game the scenario runs, made from its folder the first time."""
    name = "robotech.iso" if movies != "no" else "robotech_nomovies.iso"
    path = os.path.join(REPO, "analysis", name)
    if not os.path.exists(path):
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "make_xiso.py"),
                        scenario.game_dir(movies), path], check=True)
    return path


def hooks():
    """XEMU_REFERENCE_HOOKS: each hook at its function's address."""
    address = {name: va for va, name in symbols.load()["func"].items()}
    missing = [name for name in HOOKS.values() if name not in address]
    if missing:
        sys.exit("not in symbols.txt: " + ", ".join(missing))
    return ",".join("%s=%X" % (hook, address[name]) for hook, name in HOOKS.items())


def environment():
    """What xemu and its libraries need of the environment."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("XEMU_REFERENCE_")}
    env["PATH"] = os.pathsep.join([LIBRARIES, SLIRP, env.get("PATH", "")])
    return env


def script_format(exe):
    """Which pad scripts an xemu plays (STEP's), or a text of why that is not known. One with no mark in
    its file is the first, and is not run; one with it is asked, and has to say the same."""
    with open(exe, "rb") as f:
        marks = set(re.findall(re.escape(MARK.encode()) + rb"([0-9]+)", f.read()))
    if not marks:
        return 1
    try:
        done = subprocess.run([exe, "-reference_format"], env=environment(), capture_output=True, text=True,
                              errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return "it did not say which pad scripts it plays (%s)" % type(error).__name__
    told = re.findall("(?m)^%s([0-9]+)\\s*$" % re.escape(MARK), done.stdout)
    if done.returncode or len(told) != 1 or {told[0].encode()} != marks:
        return "it did not say which pad scripts it plays as its file does (exit code %d, %r)" % (
            done.returncode, done.stdout[:200])
    return int(told[0]) if int(told[0]) in STEP else "it plays pad scripts %s, which are not known here" % told[0]


def unplayable(script, plays):
    """Why an xemu that plays those scripts (STEP's) would not play this one as the port does, or None."""
    steps = [step for step in script.split(",") if step]
    if not steps:
        return "it has no step, and the port would read the host's pads"
    wrong = next((step for step in steps if not STEP[plays].fullmatch(step)), None)
    if wrong is not None:
        return "its step %s is more than %s" % (wrong, PLAYS[plays])
    return "it has %d steps, and they take %d" % (len(steps), STEPS) if len(steps) > STEPS else None


def same_files():
    """The files of the console's: {what each is: its path}."""
    bios = sorted(glob.glob(os.path.join(FILES, "bios", "*.bin")))
    return {"mcpx": os.path.join(FILES, "mcpx", "mcpx_1.0.bin"), "bios": bios[0] if bios else "",
            "eeprom": os.path.join(FILES, "eeprom.bin"), "hdd": os.path.join(FILES, "hdd", "xbox_hdd.qcow2")}


def disk_files(disk):
    """What is in a scenario's hard disk: each folder, and each file with its hash, by its path."""
    top, out = os.path.join(scenario.SCENARIOS, disk), {}
    if not os.path.isdir(top):
        raise ValueError("the scenario's hard disk is not there: %s" % top)
    for at, folders, names in os.walk(top):
        for name in folders + names:
            path = os.path.join(at, name)
            if os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("a scenario's hard disk has a link: %s" % path)
            out[os.path.relpath(path, top).replace("\\", "/")] = file_hash(path) if name in names else "folder"
    return out


def scenario_hash(sc):
    """The hash of what of a scenario changes its run (RUN_VALUES). With a hard disk, what is in it too, and
    the date its files are given, which the game shows (in the local time they are given it in)."""
    what = {key: sc[key] for key in RUN_VALUES}
    if sc["disk"]:
        what["disk's files"] = disk_files(sc["disk"])
        what["disk's date"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(scenario.DISK_TIME))
    return text_hash(json.dumps(what, sort_keys=True))


def made_by(side, sc, plays):
    """What makes a side's frames now: {what: its value}, to record with them and to set against it."""
    out = {"scenario rule": SCENARIO_RULE, "scenario": scenario_hash(sc), "script": text_hash(sc["script"]),
           "frames": sc["frames"], "dump": sc["dump"], "movies": sc["movies"]}
    if side == "port":
        game = scenario.game_dir(sc["movies"])
        out.update({"port": file_hash(scenario.EXE), "fixes": sc["fixes"], "game": os.path.basename(game),
                    "xbe": file_hash(os.path.join(game, "default.xbe"))})
        return out
    iso = disc(sc["movies"])
    stat = os.stat(iso)
    out.update({"xemu": file_hash(XEMU), "pad scripts": plays, "patch": text_file_hash(PATCH), "hooks": hooks(),
                "epoch": EPOCH, "disc": known_hash(iso, stat.st_size, stat.st_mtime_ns), "settings": text_hash(CONFIG)})
    out.update({what: file_hash(path) for what, path in same_files().items()})
    return out


def frames_of(side, sc):
    """The names of the frames a whole run dumps: xemu its exit frame too, and the port not."""
    return ["f%05d.bmp" % n for n in range(0, sc["frames"] + (side == "original"), sc["dump"])]


def picture_faults(folder, side, sc, since=None):
    """What is wrong with a folder's frames, one by one; with 'since', what was written before then is."""
    wanted = frames_of(side, sc)
    there = {name for name in os.listdir(folder) if name.lower().endswith(".bmp")}
    out = ["%s is missing" % name for name in wanted if name not in there]
    out += ["%s is not one of the run's frames" % name for name in sorted(there.difference(wanted))]
    for name in wanted:
        path = os.path.join(folder, name)
        if name not in there:
            continue
        try:
            height, width, _ = picture_compare.read(path).shape
        except picture_compare.PictureError as error:
            out.append(str(error))
            continue
        if (width, height) != SIZES[side]:
            out.append("%s is %d x %d, not %d x %d" % ((name, width, height) + SIZES[side]))
        if since is not None and os.path.getmtime(path) < since:
            out.append("%s was there before the run" % name)
    return out


def xemu_end_faults(code, log, sc):
    """What is wrong with how xemu's run ended ('code' None: it was killed), by its reference.log."""
    out = []
    if code is None:
        out.append("it took too long and was killed")
    elif code:
        out.append("exit code %s" % ("0x%08X" % (code & 0xFFFFFFFF) if not 0 < code < 256 else code))
    left = re.findall(r"(?m)^frame (\d+) flipped, (\d+) presented: leaving", log)
    if not left or int(left[0][0]) != sc["frames"]:
        out.append("its log does not say it reached frame %d%s" % (
            sc["frames"], " (it left at %s)" % left[0][0] if left else ""))
    elif int(left[0][1]) < sc["frames"]:
        out.append("its log has %s frames presented at frame %d" % (left[0][1], sc["frames"]))
    dumped = re.findall(r"(?m)^frame (\d+) dumped", log)
    if dumped != [str(int(name[1:6])) for name in frames_of("original", sc)]:
        out.append("its log has other frames dumped (%d) than the run's" % len(dumped))
    out += [line for line in log.splitlines() if "cannot write" in line or line.startswith("error: ")][:3]
    return out


def stamp():
    """A run's name: in the order of time, and one of its own even for two in the same second."""
    return "%s_%d" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"), os.getpid())


def folder_of(kind, side, name, when):
    """A folder of analysis/xemu_compare: running/, failed/, tried/, or a set's (kind None)."""
    return os.path.join(SETS, *([kind] if kind else []), side, *name.split("/"), when)


def unmet_faults(sc, log):
    """What of the scenario's expect lines the original did not do, by the words its log has watched."""
    missed = scenario.unmet(sc["expect"], log) if sc.get("expect") else None
    return ["on the original, " + missed] if missed else []


def cannot_play(sc, script, plays):
    """Why an xemu that plays those scripts (STEP's) cannot be set against the port in a scenario, or None."""
    why = unplayable(script, plays)
    if why:
        return "xemu's hooks would play another script (%s)" % why
    return "it has expect lines, and this xemu cannot watch the game's memory" if sc["expect"] and plays < 2 else None


def time_for_xemu(sc):
    return sc["frames"] // 60 * 6 + 180


def run_xemu(out, sc, extra):
    """Runs a scenario on xemu in a new folder: (its exit code or None, what is wrong with how it ended)."""
    files = same_files()
    os.makedirs(out)
    # (a copy: xemu writes in its own EEPROM)
    eeprom = os.path.join(out, "eeprom.bin")
    shutil.copyfile(files["eeprom"], eeprom)
    config = os.path.join(out, "xemu.toml")
    with open(config, "w", encoding="utf-8", newline="\n") as f:
        f.write(CONFIG.format(mcpx=files["mcpx"].replace("\\", "/"), bios=files["bios"].replace("\\", "/"),
                              eeprom=eeprom.replace("\\", "/"), hdd=files["hdd"].replace("\\", "/"),
                              dvd=disc(sc["movies"]).replace("\\", "/")))
    env = environment()
    env.update({"XEMU_REFERENCE_DIR": out, "XEMU_REFERENCE_SCRIPT": sc["script"],
                "XEMU_REFERENCE_DUMP": str(sc["dump"]), "XEMU_REFERENCE_EXIT": str(sc["frames"]),
                "XEMU_REFERENCE_HOOKS": extra["hooks"], "XEMU_REFERENCE_EPOCH": str(EPOCH)})
    if sc.get("expect"):
        env["XEMU_REFERENCE_WATCH"] = ",".join(sorted({it["path"] for it in sc["expect"]}))
    with open(os.path.join(out, "stderr.txt"), "w") as err:
        try:
            code = subprocess.run([XEMU, "-config_path", config, "-snapshot"], cwd=out, env=env,
                                  stdout=subprocess.DEVNULL, stderr=err, timeout=time_for_xemu(sc)).returncode
        except subprocess.TimeoutExpired:
            code = None
    try:
        with open(os.path.join(out, "reference.log"), encoding="utf-8", errors="replace") as f:
            log = f.read()
    except OSError:
        return code, xemu_end_faults(code, "", sc) + ["it wrote no reference.log"]
    return code, xemu_end_faults(code, log, sc) + unmet_faults(sc, log)


def run_port(out, sc, name):
    """Runs a scenario on the port in a new folder, as tools/scenario.py does and by it: (its exit code or
    None, what is wrong with how it ended)."""
    # scenario.run() empties RUNS/<name>: here that is a folder of this run's own, and not the scenarios'
    runs, scenario.RUNS = scenario.RUNS, os.path.dirname(out)
    try:
        # (with nothing recorded: the recordings are for the port's own comparison, and an executable from
        # before them has none)
        _, ended, code, _ = scenario.run(os.path.basename(out), dict(sc, records="no"))
    finally:
        scenario.RUNS = runs
    with open(os.path.join(out, "stderr.txt"), encoding="utf-8", errors="replace") as f:
        return code, [why for why in (ended, scenario.unmet(sc["expect"], f.read())) if why]


def move(folder, to):
    """Moves a run's folder whole: None, or why it could not be (something has it open, after a while)."""
    os.makedirs(os.path.dirname(to), exist_ok=True)
    for left in range(20, -1, -1):
        try:
            os.rename(folder, to)
            return None
        except OSError as error:
            if not left:
                return error.strerror or str(error)
            time.sleep(0.5)


def make_set(side, name, sc, plays):
    """Runs a scenario on a side and keeps it as a set when it is whole: (its folder or None, what is wrong)."""
    when = stamp()
    running, before = folder_of("running", side, name, when), made_by(side, sc, plays)
    os.makedirs(os.path.dirname(running), exist_ok=True)
    started, began = time.time(), time.monotonic()
    code, faults = run_xemu(running, sc, before) if side == "original" else run_port(running, sc, name)
    seconds = time.monotonic() - began
    faults += picture_faults(running, side, sc, started)
    after = made_by(side, sc, plays)
    faults += ["%s changed while it ran" % what for what in before if before[what] != after.get(what)]
    record = {"side": side, "name": name, "made by": before, "started": started, "seconds": round(seconds, 1),
              "date": datetime.datetime.fromtimestamp(started).isoformat(" ", "seconds"), "exit code": code}
    if faults:
        record["faults"] = faults
    else:
        record["pictures"] = {frame: file_hash(os.path.join(running, frame)) for frame in frames_of(side, sc)}
    with open(os.path.join(running, "failed.json" if faults else "set.json"), "w", encoding="utf-8",
              newline="\n") as f:
        json.dump(record, f, indent=1)
    kept = folder_of("failed" if faults else None, side, name, when)
    stuck = move(running, kept)
    if stuck:
        # (it is in running/, where nothing is ever taken as a set)
        faults.append("its folder could not be moved out of %s (%s)" % (os.path.relpath(running, SETS), stuck))
    return (None if faults else kept), faults


def newest(side, name):
    """The folder of a scenario's newest set, or None."""
    top = os.path.join(SETS, side, *name.split("/"))
    found = [os.path.join(top, when) for when in (os.listdir(top) if os.path.isdir(top) else [])
             if re.fullmatch(r"\d{8}-\d{6}-\d{6}_\d+", when)]
    return max(found, default=None)


def set_faults(folder, side, name, sc, plays):
    """Why a set is not whole and current, one reason at a time; none when it is."""
    try:
        with open(os.path.join(folder, "set.json"), encoding="utf-8") as f:
            record = json.load(f)
        made, pictures = dict(record["made by"]), dict(record["pictures"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        return ["of unknown source: it has no whole record of what made it (%s)" % type(error).__name__]
    out = []
    if (record.get("side"), record.get("name")) != (side, name):
        out.append("its record is of %s's %s" % (record.get("side"), record.get("name")))
    if record.get("exit code") != 0 or record.get("faults"):
        out.append("its record is of a run that failed")
    now = made_by(side, sc, plays)
    out += ["not current: %s is another one now" % what for what in sorted(set(now) | set(made))
            if made.get(what) != now.get(what)]
    if sorted(pictures) != frames_of(side, sc):
        out.append("its record has other frames than the run's")
    out += picture_faults(folder, side, sc, record.get("started") or 0)
    for frame, digest in sorted(pictures.items()):
        path = os.path.join(folder, frame)
        if os.path.exists(path) and file_hash(path) != digest:
            out.append("%s is not the one its run wrote" % frame)
    return out


def current(side, name, sc, plays):
    """Whether the newest set of a side is whole and current."""
    folder = newest(side, name)
    return folder is not None and not set_faults(folder, side, name, sc, plays)


def told_few(what, faults, most=8):
    print("%s" % what, flush=True)
    for fault in faults[:most]:
        print("    " + fault)
    if len(faults) > most:
        print("    and %d more" % (len(faults) - most))
    sys.stdout.flush()


def compare(name, sc, plays):
    """The newest sets of the two sides, set against each other frame by frame; False when one is not whole
    and current, or a frame is over what it is allowed."""
    folders, whole = {}, True
    for side in SIDES:
        folders[side] = newest(side, name)
        if folders[side] is None:
            faults = ["there is none"]
            if side == "original" and glob.glob(os.path.join(OLD_RUNS, *name.split("/"), "f*.bmp")):
                faults.append("what analysis/reference has is of unknown source (it has no record of what made "
                              "it): it is not compared")
        else:
            faults = set_faults(folders[side], side, name, sc, plays)
        if faults:
            whole = False
            told_few("%-10s not compared: the %s's frames%s" % (
                name, side, " (%s)" % os.path.relpath(folders[side], SETS).replace("\\", "/") if folders[side]
                else ""), faults)
    if not whole:
        return False
    most = float(sc["original"]) if "original" in sc else None
    over, worst = [], None
    for frame in frames_of("port", sc):
        pictures = [picture_compare.read(os.path.join(folders[side], frame)) for side in SIDES]
        found = picture_compare.measure(*pictures, most)
        print("  %s  %s" % (frame[:-4], picture_compare.told(found)))
        if picture_compare.over(found):
            over.append(frame[:-4])
        if worst is None or picture_compare.nearest(found) > worst[1]:
            worst = (frame[:-4], picture_compare.nearest(found), found, pictures)
    frame, times, found, pictures = worst
    image = os.path.join(SETS, "%s_%s.png" % (name.replace("/", "_"), frame))
    picture_compare.write_image(image, *pictures, found)
    measure, (value, may, at) = max(((m, f) for m, f in found.items() if f[1]), key=lambda it: it[1][0] / it[1][1])
    print("%-10s %d frames, %s; the furthest %s, its %s at %.2f of %.2f%s: %s" % (
        name, len(frames_of("port", sc)), "over what they are allowed: " + " ".join(over) if over else
        "all within what they are allowed" + ("" if most is None else " (the mean, %s)" % most) +
        (", and the mean has no limit (no `original` line)" if most is None else ""), frame, measure, value, may,
        "" if measure == "mean" else " in the area %d,%d of %d x %d" % at,
        os.path.relpath(image, REPO).replace("\\", "/")), flush=True)
    return not over


def try_script(name, sc, script, plays):
    """Runs another script on xemu, in a folder that is never a set: whether it ended as it should."""
    out = folder_of("tried", "original", name, stamp())
    sc = dict(sc, script=script, expect=[])      # (they are of the scenario's own script)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    code, faults = run_xemu(out, sc, {"hooks": hooks()})
    faults += picture_faults(out, "original", sc)
    told_few("%-10s tried (exit code %s), not compared: %s" % (name, code, os.path.relpath(out, REPO)), faults)
    return not faults


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="scenarios (all by default)")
    ap.add_argument("--compare-only", action="store_true", help="run nothing: compare the sets there are")
    ap.add_argument("--only", choices=SIDES, help="make the frames of this side alone, then compare")
    ap.add_argument("--script", help="try another pad script on xemu, for one scenario")
    args = ap.parse_args()
    if args.script is not None and (len(args.names) != 1 or args.compare_only or args.only):
        ap.error("--script takes one scenario, and neither --compare-only nor --only")
    missing = [path for path in [XEMU, PATCH, scenario.EXE, *same_files().values()] if not os.path.isfile(path)]
    if missing:
        sys.exit("not there: " + ", ".join(path or "a BIOS" for path in missing))
    plays = script_format(XEMU)
    if isinstance(plays, str):
        sys.exit("%s: %s" % (XEMU, plays))
    names = args.names or sorted(os.path.splitext(os.path.basename(p))[0]
                                 for p in glob.glob(os.path.join(scenario.SCENARIOS, "*.txt")))
    ok = True
    for name in names:
        sc = scenario.load(os.path.join(scenario.SCENARIOS, name + ".txt"))
        if sc["fixes"] == "on" or sc["disk"]:
            # a fix's scenario shows what the original does not do; and a scenario's hard disk is the
            # port's (its saves signed with the port's key), not xemu's
            print("%-10s not the original's: a scenario of the port's fixes" % name)
            continue
        why = cannot_play(sc if args.script is None else dict(sc, expect=[]),
                          sc["script"] if args.script is None else args.script, plays)
        if why:
            print("%-10s not set against the original: %s" % (name, why))
            ok = ok and not args.names and "original" not in sc
            continue
        if args.script is not None:
            ok = try_script(name, sc, args.script, plays) and ok
            continue
        made = True
        for side in () if args.compare_only else (args.only,) if args.only else SIDES:
            if side == "port" and not args.only and current(side, name, sc, plays):
                continue
            folder, faults = make_set(side, name, sc, plays)
            if folder is None:
                made = False
                told_few("%-10s the %s's run is not a set, and what there was is as it was" % (name, side), faults)
            else:
                print("%-10s %d frames of the %s's" % (name, len(frames_of(side, sc)), side), flush=True)
        # (a run that failed fails the scenario, even if an earlier set of that side is still current)
        ok = compare(name, sc, plays) and made and ok if made else False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
