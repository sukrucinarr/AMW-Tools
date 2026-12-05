"""
Name:        scenario.py
Description: runs the game through scripted scenarios and compares every dumped frame with the reference
Version:     0.6.0
Created:     25-10-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

A scenario (tests/scenarios/NAME.txt) is a pad script by frame, how many
frames to run and how often to dump one. The game runs it with the clock tied
to the frames (ROBOTECH_VIRTUAL_CLOCK, src/clock_bridge.c) and an empty save
folder of its own (ROBOTECH_SAVE_DIR), so two runs of one build present the
same frames; each dumped frame's hash is compared with the
reference kept beside the scenario (NAME.frames), which the build before a
change wrote. A function rewritten by hand has to leave every frame as it was.

    py -3 tools/scenario.py              # every scenario, against its reference
    py -3 tools/scenario.py menu         # one
    py -3 tools/scenario.py --save       # the current build's frames become the references
    py -3 tools/scenario.py --fixes off loading_disks   # a fix's scenario without its fix: it has to fail
    py -3 tools/scenario.py --repeat 20 force_of_arms   # twenty times, to see how often it comes out apart
    py -3 tools/scenario.py --no-records # nothing recorded: what a records line adds changes no frame

A run has to end by itself once its last frame is presented. One that ends any
other way fails, even with every frame dumped and exit code 0 (the window
closed). So does one that does not do what its expect lines say, though every
frame is as the reference, and it is not saved as one: the same frames say that
nothing changed, not that a shot was fired in them.
A run that fails is kept in analysis/scenarios_failed/NAME_DATE/: its
log, the first frame that differs, the last one dumped and what was run
(result.txt). Each run's result is a line of analysis/scenarios_runs.tsv.

Scenario lines (# starts a comment):
    script  f<frame>:[p<port>.]<control>[+<control>][:<hold>],...   (src/input_bridge.c's pad script)
    expect  f<frame>-f<frame> WORD rises N | becomes V | leaves V | stays
                     what a 32-bit word of the game's memory has to do between two frames, whatever else
                     it does: rise by N or more in all (its falls are not taken off), change to V, change
                     from V to another value, or not change at all. A word is a variable of symbols.txt,
                     or its address (0x1E6834); [1] is the second word of an array, +38 is 0x38 past it,
                     and >A4 0xA4 past where the word before it points: PlayerShotsFired[0],
                     PlayerRDFHeavyMissileType+38, Stats>A4. Up to 16 words in a scenario. V may be
                     hexadecimal (0x10). The game's value is seen once each frame is shown, so a press is
                     seen a frame or more after its own
    frames  N        run until frame N is presented
    dump    K        dump every K-th frame
    movies  no       run from a copy of the game without its movies (analysis/game_nomovies,
                     made from game/ the first time), which boots to the menu in seconds
    saves   compare  compare the files the game saved too (their hashes, by path)
    fixes   on       run with the port's fixes of the game's own bugs (src/port_fixes.c), for the
                     scenario of a fix; without the line they are off (ROBOTECH_FIXES=0), since the
                     references are the original's frames, bugs included
    records yes      record and compare every picture (NAME.pictures, tools/record_frames.py), the
                     game's state at each (NAME.state, tools/record_state.py) and its sound (NAME.sound,
                     tools/record_sound.py) too, whole: without the line only the dumped frames are
                     compared. With it each has to have its reference, and --save writes all of them or
                     none. They are the port's own results: as their references, they say that nothing
                     changed, not that it is as the original's
    disk    NAME     start from a copy of tests/scenarios/NAME/ as the hard disk, not an empty one
    code    f<frame> TEXT
                     enter TEXT as a code at the game menu from that frame: with L and R held,
                     left, up, down, A, right, B, START (MainMenuScreen's sequence) open a keyboard,
                     the cursor goes to each letter, OK, and A dismisses the game's answer; the
                     presses are added to the script. WEWILLWIN unlocks every mission.

xboxrecomp's runtime has no deterministic time and no frame comparison, so
this is the project's own; the frames come from the Direct3D 11 bridge
(ROBOTECH_D3D11_DUMP), the exit from ROBOTECH_EXIT_FRAME.
"""
import argparse
import datetime
import functools
import glob
import hashlib
import importlib
import os
import re
import shutil
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIOS = os.path.join(REPO, "tests", "scenarios")
EXE = os.path.join(REPO, "build", "Release", "robotech_battlecry.exe")
GAME = os.path.join(REPO, "game")
NOMOVIES = os.path.join(REPO, "analysis", "game_nomovies")
RUNS = os.path.join(REPO, "analysis", "scenarios")
FAILED = os.path.join(REPO, "analysis", "scenarios_failed")
RUNS_LOG = os.path.join(REPO, "analysis", "scenarios_runs.tsv")
LEAVING = "presented: leaving (ROBOTECH_EXIT_FRAME)"    # what src/d3d11_bridge.c logs as a whole run ends
TOLD = ("[CRASH]", "[WATCHDOG]", "[LIBRARY OUT]")    # how the log says why a run ended some other way
RECORDERS = ("record_frames", "record_state", "record_sound")   # what a records line compares besides the frames
WATCHED = 16        # the words the port follows at once (WATCH_MAX, src/d3d11_bridge.c)
EXPECT = re.compile(r"f(\d+)-f(\d+)\s+(\S+)\s+(?:(rises)\s+(\d+)|(becomes|leaves)\s+(0x[0-9A-Fa-f]+|\d+)|(stays))")
WORD = re.compile(r"(0x[0-9A-Fa-f]+|[A-Za-z_]\w*)(?:\[(\d+)\])?(?:\+([0-9A-Fa-f]+))?((?:>[0-9A-Fa-f]+)*)")
DISK_TIME = time.mktime((2002, 10, 7, 12, 0, 0, 0, 0, -1))   # a scenario's hard disk: its files' date


# MainMenuScreen's code entry: the seven presses it waits for while L and R are held, and its
# keyboard's characters, ten a row, with OK under the last row's right end; the cursor starts on OK
# and wraps round both ways.
CODE_SEQUENCE = ["left", "up", "down", "a", "right", "b", "start"]
CODE_KEYS = ["ABCDEFGHIJ", "KLMNOPQRST", "UVWXYZ0123", "456789.!$%"]


def code_script(start, text):
    """The pad script entering TEXT as a code from the game menu at frame START, and the frame its
    answer is dismissed at."""
    out = ["f%d:lt+rt:250" % start]
    out += ["f%d:%s" % (start + 40 + 30 * i, b) for i, b in enumerate(CODE_SEQUENCE)]
    t = start + 250
    row, col = 4, 9

    def press(button):
        nonlocal t
        out.append("f%d:%s:4" % (t, button))
        t += 10

    def across(to):
        right = (to - col) % 10
        for _ in range(right if right <= 5 else 10 - right):
            press("right" if right <= 5 else "left")

    press("up")
    row = 3
    for ch in text:
        rows = [r for r, keys in enumerate(CODE_KEYS) if ch in keys]
        if not rows:
            raise ValueError("%r is not on the code keyboard" % ch)
        while row != rows[0]:
            press("up" if rows[0] < row else "down")
            row += -1 if rows[0] < row else 1
        across(CODE_KEYS[rows[0]].index(ch))
        col = CODE_KEYS[rows[0]].index(ch)
        press("a")
    while row != 3:
        press("down")
        row += 1
    across(9)
    press("down")
    press("a")
    out.append("f%d:a" % (t + 40))
    return ",".join(out), t + 40


def word_path(word):
    """A word of an expect line as the port's log writes it: 0x001EA638>A4."""
    found = WORD.fullmatch(word)
    if not found:
        raise ValueError("%s is not a word of the game's memory" % word)
    name, index, past, pointers = found.groups()
    if name.startswith("0x"):
        address = int(name, 16)
    else:
        import symbols      # (here, not at the top: only a scenario with an expect line needs it)
        address = {var["name"]: at for at, var in symbols.load()["vars"].items()}.get(name)
        if address is None:
            raise ValueError("%s is not a variable of symbols.txt" % name)
    address += 4 * int(index or "0") + int(past or "0", 16)
    return "0x%08X%s" % (address, "".join(">%X" % int(step, 16) for step in pointers.split(">")[1:]))


def expectation(line):
    """An expect line's value, read: what it says, its first and last frame, its word's path, what it has to
    do and how much or which value (None for stays)."""
    found = EXPECT.fullmatch(line)
    if not found or int(found.group(1)) > int(found.group(2)):
        raise ValueError("expect %s: not f<frame>-f<frame> WORD rises N, becomes V, leaves V or stays" % line)
    first, last, word, rises, amount, changes, value, stays = found.groups()
    if rises and not int(amount):
        raise ValueError("expect %s: a rise of 0 asks for nothing" % line)
    return {"line": line, "first": int(first), "last": int(last), "path": word_path(word),
            "does": rises or changes or stays, "value": int(amount) if rises else int(value, 0) if changes else None}


def unmet(expected, log):
    """What the run whose stderr is 'log' did not do of its expect lines, or None."""
    seen = {}
    for frame, path, value in re.findall(r"(?m)^\[WATCH\] frame (\d+) (\S+) = (none|0x[0-9A-F]{8})\r?$", log):
        seen.setdefault(path, []).append((int(frame), None if value == "none" else int(value, 16)))
    missed = []
    for it in expected:
        changes = seen.get(it["path"])
        if not changes:
            missed.append("expect %s: the log says nothing of it" % it["line"])
            continue
        # what it was as the frames begin (nothing when they begin with the run), and each change in them
        before = [value for frame, value in changes if frame < it["first"]][-1:] or [None]
        values = before + [value for frame, value in changes if it["first"] <= frame <= it["last"]]
        steps = [(old, new) for old, new in zip(values, values[1:]) if old is not None and new is not None]
        if it["does"] == "rises":
            total = sum(new - old for old, new in steps if new > old)
            met, told = total >= it["value"], "it rose by %d" % total
        elif it["does"] == "stays":
            met = before[0] is not None and len(values) == 1
            told = "it changed %d times" % (len(values) - 1) if before[0] is not None else "it was none before"
        else:
            met = any((new if it["does"] == "becomes" else old) == it["value"] for old, new in steps)
            told = "it went %s" % " ".join("none" if value is None else "0x%X" % value for value in values[:8]) + (
                "..." if len(values) > 8 else "")
        if not met:
            missed.append("expect %s: %s" % (it["line"], told))
    return "; ".join(missed) or None


def load(path):
    out = {"script": "", "frames": 600, "dump": 60, "movies": "yes", "saves": "no", "fixes": "off", "disk": "",
           "records": "no", "expect": []}
    codes = []
    for line in open(path, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if not line:
            continue
        key, _, value = line.partition(" ")
        if key == "code":
            at, _, text = value.strip().partition(" ")
            codes.append(code_script(int(at.lstrip("f")), text.strip())[0])
            continue
        if key == "expect":
            out["expect"].append(expectation(value.strip()))
            continue
        out[key] = value.strip()
    out["script"] = ",".join(s for s in [out["script"]] + codes if s)
    out["frames"], out["dump"] = int(out["frames"]), int(out["dump"])
    if out["records"] not in ("yes", "no"):
        raise ValueError("%s: records %s is neither yes nor no" % (path, out["records"]))
    words = {it["path"] for it in out["expect"]}
    if len(words) > WATCHED:
        raise ValueError("%s expects something of %d words, and the port follows %d" % (path, len(words), WATCHED))
    late = [it["line"] for it in out["expect"] if it["last"] >= out["frames"]]
    if late:
        raise ValueError("%s: the run ends at frame %d, before the end of: %s" % (path, out["frames"], late[0]))
    return out


def game_dir(movies):
    if movies != "no":
        return GAME
    if not os.path.isdir(NOMOVIES):
        def skip(_, names):
            return [n for n in names if n.lower() == "vcmovie"]
        shutil.copytree(GAME, NOMOVIES, ignore=skip)
    return NOMOVIES


def how_it_ended(code, log):
    """What is wrong with how a run ended, or None. 'code' is its exit code (None: killed for taking too
    long) and 'log' what it wrote to stderr."""
    told = next((": " + line for line in log.splitlines() if line.startswith(TOLD)), "")
    if code is None:
        return "it took too long and was killed" + told
    if code:
        # (an exception's code comes as Windows gives it: 0xC0000005, an access violation)
        return "exit code %s%s" % ("0x%08X" % (code & 0xFFFFFFFF) if not 0 < code < 256 else code, told)
    if LEAVING not in log:
        return "it ended before its last frame with exit code 0 (the window closed, or the game quit)" + told
    return None


def build_id():
    """(the commit checked out, with a "+" when tracked files have changes; the executable's hash)."""
    def git(*args):
        try:
            return subprocess.run(["git", "--no-optional-locks"] + list(args), cwd=REPO, capture_output=True,
                                  text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return ""
    commit = git("rev-parse", "--short", "HEAD") or "-"
    if git("status", "--porcelain", "--untracked-files=no"):
        commit += "+"
    return commit, hashlib.md5(open(EXE, "rb").read()).hexdigest()[:8]


def recorders(sc):
    """The modules that record a scenario's runs and compare them (here, not at the top: only a scenario with a
    records line needs them)."""
    return [importlib.import_module(name) for name in RECORDERS] if sc["records"] == "yes" else []


def check_records(name, sc, save):
    """(what is wrong with a run's recordings: one that is not whole, has no reference or is not as it; with
    'save', what writes each one's reference: (its path, a function of the path to write))"""
    wrong, to_save = [], []
    for module in recorders(sc):
        reference = os.path.join(SCENARIOS, name + module.EXTENSION)
        try:
            record = module.read(os.path.join(RUNS, name), sc)
            if save:
                to_save.append((reference, functools.partial(module.save, record)))
            elif not os.path.exists(reference):
                wrong.append("no %s reference yet (--save)" % module.EXTENSION)
            else:
                wrong.append(module.compare(record, reference))
        except ValueError as error:
            wrong.append(str(error))
    return [it for it in wrong if it], to_save


def save_all(to_save):
    """Writes the references, (path, a function of the path to write) each: every one beside its place first,
    so that one that cannot be written leaves them all as they were."""
    try:
        for path, write in to_save:
            write(path + ".new")
        for path, _ in to_save:
            os.replace(path + ".new", path)
    finally:
        for path, _ in to_save:
            if os.path.exists(path + ".new"):
                os.remove(path + ".new")


def save_frames(frames, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# tools/scenario.py --save: each dumped frame (or saved file) and its hash\n")
        for key, h in sorted(frames.items()):
            f.write("%s %s\n" % (key, h))


def keep_failed(name, why, code, seconds, build, differ, sc=None):
    """Copies what tells why a run failed out of the folder the scenario's next run empties; returns where."""
    out = os.path.join(RUNS, name)
    kept = os.path.join(FAILED, "%s_%s" % (name, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    os.makedirs(kept)
    dumps = sorted(os.path.basename(path) for path in glob.glob(os.path.join(out, "f*.bmp")))
    first = ["f%s.bmp" % key for key in differ if not key.startswith("save:")][:1]
    recorded = [os.path.basename(path) for module in (recorders(sc) if sc else [])
                for path in module.settings(out, sc).values()]
    for found in sorted(set(["stderr.txt"] + first + dumps[-1:] + recorded)):
        if os.path.exists(os.path.join(out, found)):
            shutil.copy2(os.path.join(out, found), kept)
    with open(os.path.join(kept, "result.txt"), "w", encoding="utf-8", newline="\n") as f:
        for key, value in (("scenario", name), ("result", why), ("exit", code), ("seconds", "%.1f" % seconds),
                           ("commit", build[0]), ("exe", build[1]), ("dumps", len(dumps)),
                           ("differ", " ".join(differ) or "-")):
            f.write("%-8s %s\n" % (key, value))
    return os.path.relpath(kept, REPO).replace("\\", "/")


def run(name, sc):
    """Runs a scenario: ({frame or saved file: its hash}, what is wrong with how it ended or None, its exit
    code or None, the seconds it took)."""
    out = os.path.join(RUNS, name)
    shutil.rmtree(out, ignore_errors=True)
    saves = os.path.join(out, "saves")
    if sc["disk"]:
        os.makedirs(out)
        shutil.copytree(os.path.join(SCENARIOS, sc["disk"]), saves)
        # the game shows a save's date, which is its files' on the host: one date for every run, in the
        # host's own time so that it reads the same in any time zone
        for root, dirs, names in os.walk(saves):
            for n in dirs + names:
                os.utime(os.path.join(root, n), (DISK_TIME, DISK_TIME))
    else:
        os.makedirs(saves)
    # each fix's own setting would win over ROBOTECH_FIXES
    env = {k: v for k, v in os.environ.items() if not k.startswith("ROBOTECH_FIX")}
    env.update({
        "ROBOTECH_VIRTUAL_CLOCK": "1",
        "ROBOTECH_PAD_SCRIPT": sc["script"],
        "ROBOTECH_D3D11_DUMP": os.path.join(out, "f"),
        "ROBOTECH_D3D11_DUMP_EVERY": str(sc["dump"]),
        "ROBOTECH_EXIT_FRAME": str(sc["frames"]),
        "ROBOTECH_GAME_DIR": game_dir(sc["movies"]),
        # its own empty save folder: what the game finds saved changes its menus
        "ROBOTECH_SAVE_DIR": saves,
        "ROBOTECH_FIXES": "1" if sc["fixes"] == "on" else "0",
        "RECOMP_WATCHDOG_SECS": str(sc["frames"] // 60 * 3 + 60),
    })
    if sc["expect"]:
        env["ROBOTECH_WATCH"] = ",".join(sorted({it["path"] for it in sc["expect"]}))
    for module in recorders(sc):
        env.update(module.settings(out, sc))
    log = os.path.join(out, "stderr.txt")
    started = time.monotonic()
    with open(log, "w") as err:
        try:
            code = subprocess.run([EXE], cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=err,
                                  timeout=sc["frames"] // 60 * 4 + 120).returncode
        except subprocess.TimeoutExpired:
            code = None
    seconds = time.monotonic() - started
    ended = how_it_ended(code, open(log, encoding="utf-8", errors="replace").read())
    frames = {}
    for path in sorted(glob.glob(os.path.join(out, "f*.bmp"))):
        frame = int(os.path.basename(path)[1:-4])
        frames["%05d" % frame] = hashlib.md5(open(path, "rb").read()).hexdigest()
    if sc["saves"] == "compare":
        # the saves, not the partition images the runtime keeps beside them
        for root, _, names in os.walk(saves):
            for n in names:
                path = os.path.join(root, n)
                rel = os.path.relpath(path, saves).replace("\\", "/")
                if rel.startswith(("UDATA/", "TDATA/")):
                    frames["save:" + rel] = hashlib.md5(open(path, "rb").read()).hexdigest()
    return frames, ended, code, seconds


def load_reference(path):
    ref = {}
    for line in open(path, encoding="utf-8"):
        line = line.split("#")[0].split()
        if len(line) == 2:
            ref[line[0]] = line[1]
    return ref


def compare(frames, ref):
    """(what differs from the reference or None, the frames and files of it that differ)."""
    differ = [k for k in sorted(ref) if frames.get(k) != ref[k]]
    extra = sorted(k for k in frames if k.startswith("save:") and k not in ref)
    if not differ and not extra:
        return None, []
    return "%d of %d differ from the reference, the first %s%s" % (
        len(differ), len(ref), differ[0] if differ else "-",
        ("; saved too: " + ", ".join(extra)) if extra else ""), differ


def once(name, sc, args, ref_path):
    """Runs a scenario once and checks it, or saves its reference: (what is wrong or None, the frames and
    files that differ, the exit code, the seconds, how many frames and files it has)."""
    frames, ended, code, seconds = run(name, sc)
    with open(os.path.join(RUNS, name, "stderr.txt"), encoding="utf-8", errors="replace") as log:
        missed = unmet(sc["expect"], log.read())
    wrong, to_save = check_records(name, sc, args.save)
    expected_count = sc["frames"] // sc["dump"]
    dumped = sum(1 for k in frames if not k.startswith("save:"))
    why, differ = None, []
    if dumped < expected_count:
        why = "ran %d of %d dumps: the game stopped early" % (dumped, expected_count)
    elif args.save:
        if ended is None and missed is None and not wrong:
            save_all([(ref_path, functools.partial(save_frames, frames))] + to_save)
    elif not os.path.exists(ref_path):
        why = "no reference yet (--save)"
    else:
        why, differ = compare(frames, load_reference(ref_path))
    return ("; ".join(part for part in [why, ended, missed] + wrong if part) or None, differ, code, seconds,
            len(frames))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="scenarios to run (all by default)")
    ap.add_argument("--save", action="store_true", help="write the frames as the references")
    ap.add_argument("--repeat", type=int, default=1, metavar="N", help="run each scenario N times")
    ap.add_argument("--fixes", choices=["on", "off"],
                    help="run with the port's fixes on or off, whatever each scenario says")
    ap.add_argument("--no-records", action="store_true",
                    help="record nothing, whatever each scenario says: only the dumped frames are compared")
    args = ap.parse_args()
    if args.no_records and args.save:
        ap.error("--save writes every reference of a scenario, and --no-records records none")
    if args.repeat < 1 or (args.save and args.repeat > 1):
        ap.error("--repeat takes 1 or more, and only 1 with --save")
    if not os.path.exists(EXE):
        sys.exit("no build at %s" % os.path.relpath(EXE, REPO))
    names = args.names or sorted(os.path.splitext(os.path.basename(p))[0]
                                 for p in glob.glob(os.path.join(SCENARIOS, "*.txt")))
    build = build_id()
    failed = 0
    for name in names:
        sc = load(os.path.join(SCENARIOS, name + ".txt"))
        if args.fixes:
            sc["fixes"] = args.fixes
        if args.no_records:
            sc["records"] = "no"
        told = "frames and files%s" % (", every picture, the state and the sound" if sc["records"] == "yes" else "")
        wrong = 0
        for number in range(1, args.repeat + 1):
            why, differ, code, seconds, count = once(name, sc, args, os.path.join(SCENARIOS, name + ".frames"))
            with open(RUNS_LOG, "a", encoding="utf-8", newline="\n") as f:
                f.write("\t".join([datetime.datetime.now().isoformat(" ", "seconds"), build[0], build[1], name,
                                   str(code), "%.1f" % seconds, why or "ok"]) + "\n")
            label = "%-10s " % name + ("%d of %d: " % (number, args.repeat) if args.repeat > 1 else "")
            if why:
                wrong += 1
                print("%s%s (%s)" % (label, why, keep_failed(name, why, code, seconds, build, differ, sc)), flush=True)
            elif args.save:
                print("%s%d %s saved as the reference" % (label, count, told), flush=True)
            else:
                print("%s%d %s, all as the reference" % (label, count, told), flush=True)
        if args.repeat > 1:
            print("%-10s %d of %d runs failed" % (name, wrong, args.repeat), flush=True)
        failed += bool(wrong)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
