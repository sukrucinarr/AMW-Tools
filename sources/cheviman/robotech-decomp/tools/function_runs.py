"""
Name:        function_runs.py
Description: tells which of the game's functions each scenario runs, with a build that records it
Version:     0.4.0
Created:     30-11-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

    py -3.14 -B tools/function_runs.py                    # the eleven scenarios of the baseline, which it keeps
    py -3.14 -B tools/function_runs.py combat_x levels/m102   # these, and what they add to the baseline
    py -3.14 -B tools/function_runs.py --repeat 2 menu    # twice, and whether the two lists are the same
    py -3.14 -B tools/function_runs.py --read [NAME...]   # the same report from what is kept: nothing runs
    py -3.14 -B tools/function_runs.py --check            # only the checks of the build: nothing runs
    py -3.14 -B tools/function_runs.py --minutes 20 menu save   # no scenario is started after 20 minutes
    py -3.14 -B tools/function_runs.py --read --keep      # the baseline, from the eleven's results kept
    py -3.14 -B tools/function_runs.py --read --before baseline_31ba8ceb.json   # what it changed from another

A FUNCTION THAT RAN IS NOT ONE THAT WAS CHECKED: it started at least once, which says nothing of its
branches, of its other calls, or of whether what it did is right. One that did not run is checked by no
scenario, and that is what this is for.

It needs the build that records them, in a folder of its own, made with MSVC for x64 (src/trace/trace.cmake
has why it is as it is):

    cmake -S . -B build/ronda2/trace/cmake -G "Visual Studio 18 2026" -A x64 -DROBOTECH_TRACE_FUNCTIONS=ON
    cmake --build build/ronda2/trace/cmake --config Release --target robotech_battlecry

This runs it by tools/scenario.py's own code, so that a scenario is run, ended and compared with its
reference as there. Its folders (the runs, the failures, the runs' log) are taken to this tool's own.
Everything is in build/ronda2/trace/ (--folder), which git ignores:

    cmake/              the build
    results/NAME.json   what a scenario ran, and with which build; written only for a whole run
    baseline.json       the eleven's together, for what comes after to be set against; a new one of another
                        executable leaves the one before as baseline_EXECUTABLE.json, and its report
    baseline.txt        the eleven's report whole, with every function that never ran
    report.txt          the same of the last scenarios named, with the baseline
    scenarios/ ...      scenario.py's folders

The eleven take some 20 minutes once. Taken in several turns (by their names, each with its own result), they
become the baseline with --read --keep, if they are all of one executable and each is as its reference.
scenario.py's limits of time are for the normal build: here the game has five times as long. What a scenario's
records line asks for (every picture, the state and the sound) is neither recorded nor compared, only its
dumped frames, saved files and expect lines, unless --records is given: each result says which.
Scenarios given by name never change the baseline, the eleven's own either.

What has to be so for a run to count, and if it is not the command fails, keeps nothing of that run and
gives no totals:
    - it ended by itself after its last frame, and every frame and saved file is as its reference; one with
      no reference yet is taken only with --no-reference, and its result says it was set against none;
    - its list is whole and is of the executable whose map is read (the header's stamp and the last line);
    - each place in it is the recorder's call in one function of the map;
    - a function whose entry for the recompiled code (NAME_entry) ran, ran itself;
    - every function that xboxrecomp's own record says was called through a pointer in that run is in it.
      That record is made at the call and not in the function, so it knows nothing of the recorder. It has
      decompiled and recompiled functions, and none of those written by hand: the C calls those by name.
Before any run, in the executable (--check): no function of the game is missing, none has the code of
another, each has the recorder's call once, and each call by name that the C written by the decompiler and by
hand makes to a function of those two kinds is in the code of the function that makes it, counted one by one:
none was put in its caller, nor left out because its result is not used. A build older than its sources, by MSBuild's record of the
files it read, is refused (--old-build takes it, and its results say so).

The functions are counted by their address in the original, from two lists, and neither is to be divided
by the other:
    entries     every address the recompiled code can call (src/recomp/gen/recomp_dispatch.c) but the
                libraries': decompiled (analysis/decompiled_functions.json), written by hand
                (tools/hand_functions.py), and the rest, recompiled. NAME and NAME_entry are one.
    functions   the entries that are not a piece of another one: the disassembler took some places inside
                a function for functions. It is the audit's list of 30-11-2026, worked out again: an entry
                is a piece when all the code reached by its jumps is in another's, which starts before it
                and goes through it.
A piece that ran says that part of the function it belongs to ran, but not that the function started: those
are told apart. The libraries' functions (the XDK's and Bink's, by symbols.txt's files and their names)
are in neither list; the ones that ran are kept in the results.
"""
import argparse
import bisect
import collections
import contextlib
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import hand_functions  # noqa: E402
import scenario        # noqa: E402
import symbols         # noqa: E402

FOLDER = os.path.join(REPO, "build", "ronda2", "trace")
ANALYSIS = os.path.join(REPO, "analysis")
DISPATCH = os.path.join(REPO, "src", "recomp", "gen", "recomp_dispatch.c")
DECOMPILED = os.path.join(ANALYSIS, "decompiled_functions.json")
DISASSEMBLED = os.path.join(ANALYSIS, "disasm", "functions.json")
XBE = os.path.join(ANALYSIS, "default.xbe")
CALLED = os.path.join(ANALYSIS, "icall_targets.dump")   # xboxrecomp's record of the calls through a pointer
# the eleven scenarios there were on 30-11-2026
BASELINE = ["ambush_hills", "besieged", "force_of_arms", "goodbye_graystone", "loading_disks", "menu",
            "mission1", "rebel_revenge", "save", "save_name", "training"]
KINDS = ["decompiled", "by hand", "recompiled"]
LIBRARY_FILES = ("xdk/", "bink/")
LIBRARY_NAMES = ("crt_", "xapi_", "Bink", "krnl_")      # the library functions filed among the game's
NO_REFERENCE = "no reference yet (--save)"              # scenario.py's words when that is all that is wrong
MARKS = 64 << 20                                        # src/trace/function_marks.c's FUNCTION_MARKS
WARNING = ("A function that ran is not one that was checked: it started at least once, which says nothing\n"
           "of its branches nor of whether what it did is right.")
# Subjects the next scenarios are about, by the functions' names (and their file): a search, not a count of
# anything the game has. What each one leaves out is in no subject, not in none of the lists.
TOPICS = [
    ("weapons and firing", r"Weapon|Fire(?![a-z])|Missile|LockOn|Reticle|Ammo|Sniper|Bullet|Projectile|Laser"
                           r"|Cannon|Shot(?![a-z])|Gun(?![a-z])", ("game/weapons",)),
    ("hits", r"Hits?(?![a-z])|Impact", ()),
    ("damage and death", r"Damage|Death|Dying|BlowUp|Explo[ds]|Destroyed(?![a-z])|Health|Shield|Debris"
                         r"|Kill(?![a-z])", ()),
    ("a mission's end", r"Mission(?:Complete|Failed|End)|SessionCheckEnd|Debrief|Medal|Award", ()),
    ("pause", r"Pause", ()),
    ("versus and two players", r"Versus|TwoPlayer|SecondPlayer", ("game/versus",)),
]

Function = collections.namedtuple("Function", "address name kind subject body symbols")


class Problem(Exception):
    """Why a run or a build cannot be trusted."""


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


# ── The game's functions ──────────────────────────────────────────────────────────────────────────────────

class Game:
    """The game's functions by their address in the original, and the libraries' names."""

    def __init__(self):
        sym = symbols.load()
        names = sym["func"]
        files = sorted(sym["files"])
        starts = [address for address, _, _ in files]
        table = {int(address, 16): symbol for address, symbol in
                 re.findall(r"\{ 0x([0-9A-F]{8})u, \(recomp_func_t\)(\w+) \}", read_text(DISPATCH))}
        decompiled = {int(address, 16): entry for address, entry in json.load(open(DECOMPILED)).items()}
        by_hand = {address: found[0] for address, found in hand_functions.hand_functions()[0].items()}
        listed = {int(f["start"], 16): f for f in json.load(open(DISASSEMBLED))}
        both = set(decompiled) & set(by_hand)
        missing = (set(decompiled) | set(by_hand)) - set(table)
        if both or missing:
            raise Problem("the lists of functions do not agree: %s in two of them, %s in no table of the "
                          "recompiler's" % (hexes(both), hexes(missing)))
        self.functions, self.libraries, self.unlisted = {}, {}, {}
        for address, symbol in sorted(table.items()):
            position = bisect.bisect_right(starts, address) - 1
            subject = files[position][1] if position >= 0 else ""
            kind = "decompiled" if address in decompiled else "by hand" if address in by_hand else "recompiled"
            entry = decompiled.get(address) or by_hand.get(address)
            body = entry[:-len("_entry")] if entry else symbol
            name = names.get(address, body)
            if subject.startswith(LIBRARY_FILES) or name.startswith(LIBRARY_NAMES):
                self.libraries[address] = symbol
            elif address not in listed or listed[address]["section"] != ".text":
                # the recompiler's way into the middle of a function, which is in no list of functions
                self.unlisted[address] = symbol
            else:
                # (the port's fix of one, NAME_port, has NAME_entry's place in the recompiler's table)
                others = {symbol, entry} - {None, body} if entry else {symbol + "_gen"}
                self.functions[address] = Function(address, name, kind, subject, body, others)
        self.ends = {address: int(f["end"], 16) for address, f in listed.items()}

    def pieces(self, kept):
        """{entry: the first function it is a piece of}, by the code each one's jumps reach (the audit's
        inv4.py and inv5.py of 30-11-2026); 'kept' is a file for it, since it takes a while."""
        digest = hashlib.sha256()
        for path in (DISASSEMBLED, XBE, os.path.join(REPO, "tools", "console", "x86", "disassembler.py"),
                     os.path.abspath(__file__)):
            digest.update(open(path, "rb").read())
        digest.update(repr(sorted(self.functions)).encode())
        with contextlib.suppress(OSError, ValueError, KeyError):
            found = json.load(open(kept))
            if found["key"] == digest.hexdigest():
                return {int(piece, 16): int(whole, 16) for piece, whole in found["pieces"].items()}
        for folder in ("core", "console"):
            sys.path.insert(0, os.path.join(REPO, "tools", folder))
        from x86 import disassembler
        program = disassembler.Program({})
        reached = {}
        for entry in self.functions:
            code, seen, work = program.function(entry).instructions, set(), [entry]
            while work:
                at = work.pop()
                while at in code and at not in seen:
                    seen.add(at)
                    instruction = code[at]
                    if instruction.flow in (disassembler.FLOW_RETURN, disassembler.FLOW_STOP):
                        break
                    if instruction.flow in (disassembler.FLOW_BRANCH, disassembler.FLOW_COMPUTED):
                        work.extend(instruction.targets)
                        if instruction.flow == disassembler.FLOW_COMPUTED:
                            break
                    at = instruction.targets[0] if instruction.flow == disassembler.FLOW_JUMP \
                        else instruction.next
            # the bytes, and not where each instruction starts, as the audit did
            reached[entry] = {byte for at in seen for byte in range(at, at + code[at].length)}
        entries = sorted(self.functions)
        pieces = {}
        for position, entry in enumerate(entries):
            for before in reversed(entries[max(0, position - 450):position]):
                if self.ends[before] > entry and entry in reached[before] and reached[entry] <= reached[before]:
                    pieces[entry] = before
        with open(kept, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"key": digest.hexdigest(),
                       "pieces": {"0x%08X" % piece: "0x%08X" % whole for piece, whole in pieces.items()}}, f,
                      indent=0)
        return pieces


def hexes(addresses, most=6):
    found = sorted(addresses)
    return "%d (%s%s)" % (len(found), ", ".join("0x%08X" % a for a in found[:most]),
                          ", ..." if len(found) > most else "") if found else "none"


# ── The build ─────────────────────────────────────────────────────────────────────────────────────────────

class Build:
    """The executable that records the functions and the linker's map of it: the recorder's call in each
    function, {where it returns to: the function's symbol}."""

    def __init__(self, folder):
        self.exe = os.path.join(folder, "cmake", "Release", "robotech_battlecry.exe")
        map_path = os.path.splitext(self.exe)[0] + ".map"
        for path in (self.exe, map_path):
            if not os.path.exists(path):
                raise Problem("no %s: src/trace/trace.cmake says how the build is made" % shown(path))
        self.data = open(self.exe, "rb").read()
        self.md5 = hashlib.md5(self.data).hexdigest()[:8]
        header = struct.unpack_from("<I", self.data, 0x3C)[0]
        sections, self.stamp = struct.unpack_from("<HI", self.data, header + 6)
        optional = struct.unpack_from("<H", self.data, header + 20)[0]
        self.size = struct.unpack_from("<I", self.data, header + 24 + 56)[0]
        self.code = []      # (where it is in the image, its bytes) of each section of code
        for n in range(sections):
            at = header + 24 + optional + 40 * n
            size, start, raw_size, raw = struct.unpack_from("<IIII", self.data, at + 8)
            if struct.unpack_from("<I", self.data, at + 36)[0] & 0x20000000:
                self.code.append((start, self.data[raw:raw + min(size, raw_size)]))
                if start + size > MARKS:
                    raise Problem("the code ends past the last mark of src/trace/function_marks.c")
        self.read_map(read_text(map_path))
        self.find_calls()

    def read_map(self, text):
        stamp = re.search(r"(?m)^ Timestamp is ([0-9a-f]+) ", text)
        base = re.search(r"(?m)^ Preferred load address is ([0-9a-f]+)", text)
        if not stamp or not base or int(stamp.group(1), 16) != self.stamp:
            raise Problem("the map is not this executable's: their stamps differ")
        self.at = collections.defaultdict(set)      # {symbol: where it is}; a static one can be in several
        self.named = collections.defaultdict(list)  # {where: [(symbol, its object file)]}
        for symbol, address, where in re.findall(
                r"(?m)^ [0-9a-f]{4}:[0-9a-f]{8}\s+(\S+)\s+([0-9a-f]{16}) f (?:i )?\s*(\S+)\s*$", text):
            offset = int(address, 16) - int(base.group(1), 16)
            self.at[symbol].add(offset)
            self.named[offset].append((symbol, where))
        if "_penter" not in self.at:
            raise Problem("the build does not record its functions (ROBOTECH_TRACE_FUNCTIONS)")
        self.offsets = sorted(self.named)

    def owner(self, offset):
        """Where the function that has the code at 'offset' starts."""
        position = bisect.bisect_right(self.offsets, offset) - 1
        return self.offsets[position] if position >= 0 else None

    def find_calls(self):
        """The calls and jumps between the map's functions, {where one starts: {one it calls: how many times}},
        and the recorder's. They are told by their bytes: one that only looks like a call has to have the exact
        distance to a function's start."""
        recorder = next(iter(self.at["_penter"]))
        starts = set(self.offsets)
        self.calls = collections.defaultdict(collections.Counter)
        self.sites = {}
        self.recorded = collections.Counter()
        for start, code in self.code:
            for found in re.finditer(rb"[\xE8\xE9]", code):
                at = found.start()
                if at + 5 > len(code):
                    continue
                target = start + at + 5 + struct.unpack_from("<i", code, at + 1)[0]
                if target not in starts:
                    continue
                caller = self.owner(start + at)
                if target == recorder:
                    self.sites[start + at + 5] = caller
                    self.recorded[caller] += 1
                else:
                    self.calls[caller][target] += 1

    def check(self, game):
        """What would make a function be missed or taken for another one: [why]."""
        wrong = []
        owners = collections.defaultdict(set)
        for f in game.functions.values():
            for symbol in [f.body] + sorted(f.symbols):
                places = self.at.get(symbol, set())
                if not places and symbol.endswith("_gen"):
                    continue        # (only the ones src/recomp_manual.c wraps have it)
                if len(places) != 1:
                    wrong.append("%s (0x%08X) is in %d places of the executable" % (symbol, f.address, len(places)))
                    continue
                place = next(iter(places))
                owners[place].add(symbol)
                if self.recorded[place] != 1:
                    wrong.append("%s (0x%08X) has the recorder's call %d times"
                                 % (symbol, f.address, self.recorded[place]))
        wrong += ["the same code for %s" % ", ".join(sorted(same)) for same in owners.values() if len(same) > 1]
        missing, self.calls_checked = self.check_calls(game)
        wrong += ["%s calls %s %d times in the C and %d in the executable" % pair for pair in missing]
        return wrong

    def check_calls(self, game):
        """The calls by name in the C of the decompiler's and the one written by hand that the executable has
        fewer of, [(the function, the one it calls, how many in the C, how many in the executable)], and how
        many calls the C has."""
        bodies = {f.body for f in game.functions.values() if f.kind != "recompiled"}
        missing, checked = [], 0
        for name, text in c_functions().items():
            if name not in bodies:
                continue
            place = next(iter(self.at[name]), None)
            for called, count in sorted(called_times(text).items()):
                if called not in bodies:
                    continue
                checked += count
                found = sum(self.calls[place][target] for target in self.at[called])
                if found < count:
                    missing.append((name, called, count, found))
        return missing, checked


def shown(path):
    return os.path.relpath(path, REPO).replace("\\", "/")


def read_sources(exe):
    """The files of the project that the executable's build read, its headers too, by MSBuild's record of
    each compilation: their paths, in Windows' lower case."""
    output = os.path.normcase(os.path.join(REPO, "build")) + os.sep
    read = set()
    records = glob.glob(os.path.join(os.path.dirname(os.path.dirname(exe)), "robotech_battlecry.dir", "Release",
                                     "*.tlog", "*.read.*.tlog"))
    for record in records:
        # (one line a file, the sources of a compilation first, after a ^, with a | between them; the one of
        # CMake's own steps is not in UTF-16 as the others are)
        with open(record, "rb") as f:
            text = f.read()
        for line in text.decode("utf-16" if text[:2] == b"\xff\xfe" else "utf-8", "ignore").splitlines():
            for path in line.lstrip("^").split("|"):
                path = os.path.normcase(path)
                if path.startswith(os.path.normcase(REPO) + os.sep) and not path.startswith(output):
                    read.add(path)
    if not any(path.endswith(os.sep + "decompiled.c") for path in read):
        raise Problem("MSBuild's record of the files it read (*.read.*.tlog) is not beside the build")
    return read


def newer_sources(exe):
    """The sources of the build that are not as they were when the executable was made: those it read, what
    makes the build, and any in the folders CMakeLists.txt takes whole that it did not have. Not whatever
    else is in src/: a file that is in no build yet changes nothing."""
    made, read = os.path.getmtime(exe), read_sources(exe)
    whole = [os.path.join(REPO, "CMakeLists.txt")] + glob.glob(os.path.join(REPO, "src", "trace", "*"))
    for folder, pattern in (("decompiled", "*.c"), ("game", "**/*.c"), ("recomp/gen", "**/*.c")):
        whole += glob.glob(os.path.join(REPO, "src", folder, pattern), recursive=True)
    out = {shown(path) for path in whole if os.path.getmtime(path) > made}
    return sorted(out | {shown(path).lower() for path in read if not os.path.exists(path)
                         or os.path.getmtime(path) > made and shown(path).lower() not in {p.lower() for p in out}})


# ── The C ─────────────────────────────────────────────────────────────────────────────────────────────────

C_FUNCTION = re.compile(r"(?ms)^(?!static inline)\w[\w \*]*?\b(\w+)\(([^;{}]*?)\)\n\{\n(.*?)^\}")
NOT_CODE = re.compile(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", re.S)


def c_functions(cache={}):
    """{name: its body} of the decompiled C and the C written by hand, without comments nor texts."""
    if not cache:
        paths = [os.path.join(REPO, "src", "decompiled", "decompiled.c")]
        for root, _, names in os.walk(os.path.join(REPO, "src", "game")):
            paths += [os.path.join(root, name) for name in names if name.endswith(".c")]
        for path in paths:
            text = NOT_CODE.sub(lambda part: "\n" * part.group(0).count("\n") or " ", read_text(path))
            for name, _, body in C_FUNCTION.findall(text):
                cache[name] = body
    return cache


def called_times(text):
    """{name: how many times the text calls it}."""
    return collections.Counter(re.findall(r"\b([A-Za-z_]\w*)\s*\(", text))


def called_names(text):
    return set(called_times(text))


# ── A run ─────────────────────────────────────────────────────────────────────────────────────────────────

class SlowerRuns:
    """scenario.py's subprocess, with more time for the game: the build that records the functions takes
    longer, and scenario.py's limits (the run's, and xboxrecomp's watchdog, which counts all the time of a
    run and not a hang's) are for the normal one. A game that hangs is still ended, later."""
    MORE = 5

    def run(self, command, **options):
        if command == [scenario.EXE]:
            options["timeout"] *= self.MORE
            options["env"] = dict(options["env"])
            options["env"]["RECOMP_WATCHDOG_SECS"] = str(int(options["env"]["RECOMP_WATCHDOG_SECS"]) * self.MORE)
        return subprocess.run(command, **options)

    def __getattr__(self, name):
        return getattr(subprocess, name)


def redirect(folder, exe):
    """scenario.py's executable and folders, this tool's: whatever it has in analysis/, but the copy of the
    game without its movies, which is read. And its time limits (SlowerRuns)."""
    scenario.subprocess = SlowerRuns()
    for name, value in list(vars(scenario).items()):
        if isinstance(value, str) and value.startswith(ANALYSIS + os.sep) and name != "NOMOVIES":
            setattr(scenario, name, os.path.join(folder, os.path.relpath(value, ANALYSIS)))
    for name in ("RUNS", "FAILED", "RUNS_LOG"):
        if not getattr(scenario, name, REPO).startswith(folder + os.sep):
            raise Problem("tools/scenario.py no longer has its folder %s as this tool knows it" % name)
    scenario.EXE = exe


def play(name, no_reference, records=False):
    """Runs a scenario with scenario.py, and records what its records line says when 'records': the file its
    functions were written to, the seconds it took and whether it was compared with a reference. Problem when
    scenario.py says it failed."""
    marks = os.path.join(scenario.RUNS, name, "functions.txt")
    reference = os.path.exists(os.path.join(scenario.SCENARIOS, name + ".frames"))
    if not reference and not no_reference:
        raise Problem("it has no reference to be set against, so nothing would say that recording the functions "
                      "changed nothing (--no-reference takes it all the same)")
    with contextlib.suppress(FileNotFoundError):
        os.remove(marks)
    os.makedirs(scenario.RUNS, exist_ok=True)
    before = read_text(scenario.RUNS_LOG).splitlines() if os.path.exists(scenario.RUNS_LOG) else []
    arguments, sys.argv = sys.argv, ["scenario.py", name] + ([] if records else ["--no-records"])
    os.environ["ROBOTECH_FUNCTION_RUNS"] = marks
    said = io.StringIO()
    code = 1
    try:
        with contextlib.redirect_stdout(said):
            scenario.main()
        code = 0
    except SystemExit as end:
        code = end.code
    except (OSError, ValueError) as error:      # (a line of the scenario that cannot be read, say)
        raise Problem("scenario.py could not run it: %s" % error) from error
    finally:
        sys.argv = arguments
        del os.environ["ROBOTECH_FUNCTION_RUNS"]
    after = read_text(scenario.RUNS_LOG).splitlines() if os.path.exists(scenario.RUNS_LOG) else []
    # (its log has one line more, this run's: without one nothing ran, and the last line is of another run)
    new = [line.split("\t") for line in after[len(before):]]
    if len(new) != 1 or len(new[0]) != 7 or new[0][3] != name:
        raise Problem("tools/scenario.py did not log the run as this tool knows it: %r, and it said: %s (%r)"
                      % (after[len(before):], said.getvalue().strip(), code))
    seconds, why = float(new[0][5]), new[0][6]
    if code and (reference or why != NO_REFERENCE):
        raise Problem(said.getvalue().strip() or "scenario.py ended with %r" % code)
    return marks, seconds, reference


def read_marks(path, build):
    """Where the recorder's calls that ran return to, from a run's file."""
    if not os.path.exists(path):
        raise Problem("the run left no list of functions")
    lines = read_text(path).split("\n")
    image = "image %08X %08X" % (build.stamp, build.size)
    if lines[:2] != ["function runs 1", image]:
        raise Problem("its list of functions is not of this executable: %r" % lines[:2])
    if len(lines) < 4 or lines[-1] or lines[-2] != "end %08X" % (len(lines) - 4):
        raise Problem("its list of functions is cut short: it ends with %r" % lines[-2:])
    found = {int(line, 16) for line in lines[2:-2]}
    if len(found) != len(lines) - 4:
        raise Problem("its list of functions has some twice")
    return found


def functions_that_ran(marks, build, game):
    """What a run's marks say: the game's functions (by address) and the pieces told apart later, the
    libraries', the unlisted entries, and the other functions recorded, by name."""
    unknown = sorted(mark for mark in marks if mark not in build.sites)
    if unknown:
        raise Problem("%s are no call of the recorder's in the executable" % hexes(unknown))
    starts = {build.sites[mark] for mark in marks}
    ran = {symbol for start in starts for symbol, _ in build.named[start]}
    found = {f.address for f in game.functions.values() if f.body in ran}
    for f in game.functions.values():
        # the game's function is its body: an entry whose body did not run would be a function lost (for a
        # wrapped one the wrapper is what stands at the address, and its own body may well not run)
        if f.kind != "recompiled" and f.address not in found and f.symbols & ran:
            raise Problem("%s ran, and %s did not" % (", ".join(sorted(f.symbols & ran)), f.body))
    known = {symbol for f in game.functions.values() for symbol in f.symbols | {f.body}}
    libraries = {address for address, symbol in game.libraries.items() if symbol in ran}
    unlisted = {address for address, symbol in game.unlisted.items() if symbol in ran}
    known |= set(game.libraries.values()) | set(game.unlisted.values())
    return found, libraries, unlisted, sorted(ran - known)


def check_called(game, ran, since):
    """Sets a run against xboxrecomp's record of the functions it called through a pointer (its targets that
    are a function: flag 1), which has nothing to do with the recorder: the functions in both, and how many
    of each kind. Problem when one of them is not in 'ran'."""
    if not os.path.exists(CALLED) or os.path.getmtime(CALLED) < since:
        raise Problem("the run left no %s to set its functions against" % shown(CALLED))
    called = {int(address, 16) for address, flags in re.findall(r"(?m)^([0-9A-F]{8}) (\d+)$", read_text(CALLED))
              if int(flags) & 1}
    called = {address for address in called if address in game.functions or address in game.libraries}
    if called - ran:
        raise Problem("called through a pointer, and not among the functions that ran: %s" % hexes(called - ran))
    counts = collections.Counter(game.functions[address].kind if address in game.functions else "libraries"
                                 for address in called)
    return called, dict(sorted(counts.items()))


def measure(name, args, build, game):
    """Runs a scenario args.repeat times and gives its result, kept when every run was whole."""
    runs = []
    for number in range(args.repeat):
        since = datetime.datetime.now().timestamp()
        marks, seconds, reference = play(name, args.no_reference, args.records)
        ran, libraries, unlisted, others = functions_that_ran(read_marks(marks, build), build, game)
        called = check_called(game, ran | libraries, since)
        runs.append((ran, libraries, unlisted, others, seconds, called))
        print("%-20s %d functions of the game's in %.1f s%s, %s" % (
            name, len(ran), seconds, " (%d of %d)" % (number + 1, args.repeat) if args.repeat > 1 else "",
            "as its reference" if reference else "WITH NO REFERENCE"), flush=True)
    always, ever = set.intersection(*[run[0] for run in runs]), set.union(*[run[0] for run in runs])
    for address in sorted(ever - always):
        print("    not in every run: 0x%08X %s (%s)" % (
            address, game.functions[address].name, ", ".join("yes" if address in run[0] else "no" for run in runs)))
    if args.repeat > 1 and ever == always:
        print("    the %d runs have the same functions" % args.repeat)

    def listed(addresses):
        return ["0x%08X" % address for address in sorted(addresses)]
    commit, exe = scenario.build_id()
    result = {
        "scenario": name, "when": datetime.datetime.now().isoformat(" ", "seconds"), "commit": commit, "exe": exe,
        "runs": len(runs), "seconds": [round(run[4], 1) for run in runs],
        "reference": reference, "old build": args.newer,
        "recordings": "compared" if args.records and scenario.load(
            os.path.join(scenario.SCENARIOS, name + ".txt"))["records"] == "yes" else "none",
        "called through a pointer too": [run[5][1] for run in runs],
        "called through a pointer": listed(set.union(*[run[5][0] for run in runs])),
        "ran": listed(always), "not in every run": listed(ever - always),
        "libraries": listed(set.union(*[run[1] for run in runs])),
        "unlisted entries": listed(set.union(*[run[2] for run in runs])),
        "others": sorted(set.union(*[set(run[3]) for run in runs]))}
    path = os.path.join(args.folder, "results", name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, result)
    return result


def write_json(path, value):
    with open(path + ".new", "w", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=1)
        f.write("\n")
    os.replace(path + ".new", path)


# ── The report ────────────────────────────────────────────────────────────────────────────────────────────

class Report:
    def __init__(self, game, pieces, out):
        self.game, self.pieces, self.out = game, pieces, out
        self.entries = set(game.functions)
        self.whole = self.entries - set(pieces)
        self.lines = []

    def say(self, text="", only_file=False):
        self.lines.append(text)
        if not only_file:
            print(text)

    def by_kind(self, addresses):
        count = collections.Counter(self.game.functions[address].kind for address in addresses)
        return [count[kind] for kind in KINDS] + [len(addresses)]

    def ran(self, result):
        """A result's functions; the ones that are in no list any more are told, and left out."""
        ran = {int(address, 16) for address in result["ran"]}
        gone = ran - self.entries
        if gone:
            self.say("%s: in no list of today's, not counted: %s" % (result["scenario"], hexes(gone)))
        return ran & self.entries

    def table(self, rows):
        """Rows of (name, functions, what to say at the end), counted in both lists."""
        head = "%-22s" % "" + "%33s" % "entries" + "   " + "%33s" % "functions"
        self.say(head)
        cells = "".join("%8s" % title for title in ("decomp.", "by hand", "recomp.", "all"))
        self.say("%-22s%33s   %33s" % ("", cells, cells))
        for name, addresses, more in rows:
            self.say("%-22s%33s   %33s%s" % (
                name[:22], "".join("%8d" % n for n in self.by_kind(addresses)),
                "".join("%8d" % n for n in self.by_kind(addresses & self.whole)), "   " + more if more else ""))

    def lists(self):
        counts, whole = self.by_kind(self.entries), self.by_kind(self.whole)
        self.say(WARNING)
        self.say()
        self.say("Entries: %d = %d decompiled (analysis/decompiled_functions.json) + %d by hand "
                 "(tools/hand_functions.py) + %d recompiled," % (counts[3], counts[0], counts[1], counts[2]))
        self.say("  the recompiler's table (recomp_dispatch.c) without the libraries' %d and the %d entries in no "
                 "list of functions%s." % (len(self.game.libraries), len(self.game.unlisted),
                                           " (%s)" % ", ".join("0x%08X" % a for a in sorted(self.game.unlisted))
                                           if self.game.unlisted else ""))
        self.say("Functions: %d = %d + %d + %d, the entries that are not one of the %d pieces of others."
                 % (whole[3], whole[0], whole[1], whole[2], len(self.pieces)))
        self.say("Neither list's count is to be divided by the other's.")
        self.say()

    def never(self, ran):
        """What never ran, by subject and by topic, and its names in the file."""
        ran_whole, by_piece = ran & self.whole, collections.defaultdict(set)
        for piece in ran & set(self.pieces):
            whole = self.pieces[piece]
            while whole in self.pieces:
                whole = self.pieces[whole]
            by_piece[whole].add(piece)
        only = {whole for whole in by_piece if whole not in ran}
        self.say()
        self.say("Functions that never started: %d of %d; of %d of them a piece ran."
                 % (len(self.whole - ran), len(self.whole), len(only)))
        groups = collections.defaultdict(set)
        for address in self.whole:
            groups[self.game.functions[address].subject].add(address)
        ordered = sorted(groups, key=lambda subject: (-len(groups[subject] - ran_whole), subject))
        self.say()
        self.say("By subject (symbols/symbols.txt's files), the most that never ran first:")
        self.say("%-26s%8s%8s%8s" % ("", "all", "ran", "never"))
        for position, subject in enumerate(ordered):
            group = groups[subject]
            self.say("%-26s%8d%8d%8d" % (subject, len(group), len(group & ran), len(group - ran)), position >= 25)
        if len(ordered) > 25:
            print("(%d subjects more in the file)" % (len(ordered) - 25))
        self.say()
        self.say("By what their names say (a search of the names, not a list of what the game has; a function "
                 "can be in more than one):")
        self.say("%-26s%8s%8s%8s" % ("", "all", "ran", "never"))
        topics = []
        for title, pattern, subjects in TOPICS:
            group = {address for address in self.whole if re.search(pattern, self.game.functions[address].name)
                     or self.game.functions[address].subject in subjects}
            topics.append((title, group))
            self.say("%-26s%8d%8d%8d" % (title, len(group), len(group & ran), len(group - ran)))
        for title, group in topics:
            self.names("%s: never ran" % title, group - ran)
        for subject in ordered:
            self.names("%s: never ran" % subject, groups[subject] - ran)
        self.names("Never started, but a piece of it ran", only)
        self.names("Pieces that ran", ran & set(self.pieces))

    def names(self, title, addresses):
        self.say("", True)
        self.say("%s (%d)" % (title, len(addresses)), True)
        for address in sorted(addresses):
            f = self.game.functions[address]
            self.say("  0x%08X %-11s %s" % (address, f.kind, f.name), True)

    def scenarios(self, results, baseline):
        """The results of some scenarios: each one's, what it alone adds, and all of them, beside the
        baseline's when there is one (what they add to it)."""
        ran = {result["scenario"]: self.ran(result) for result in results}
        together = set().union(*ran.values())
        before = set()
        if baseline is not None:
            for result in baseline["results"]:
                before |= self.ran(result)
        rows = []
        for result in results:
            name = result["scenario"]
            others = set().union(*[ran[other] for other in ran if other != name]) | before
            alone = ran[name] - others
            told = "%s s; " % "/".join("%.0f" % s for s in result["seconds"])
            if baseline is not None:
                adds = ran[name] - before
                told += "adds %d entries, %d functions; " % (len(adds), len(adds & self.whole))
            told += "alone: %d entries, %d functions" % (len(alone), len(alone & self.whole))
            told += "" if result["reference"] else "; NO REFERENCE"
            told += "; OLD BUILD" if result["old build"] else ""
            # (a result from before 01-12-2026 has none)
            told += "; recordings compared" if result.get("recordings") == "compared" else ""
            told += "; %d not in every run" % len(result["not in every run"]) if result["not in every run"] else ""
            rows.append((name, ran[name], told))
        everything = together | before
        rows.append(("all of them", together, ""))
        if baseline is not None:
            rows.append(("the baseline", before, "of %s, executable %s" % (baseline["when"], executables(baseline))))
            rows.append(("they add to it", together - before, ""))
            rows.append(("with the baseline", everything, ""))
        rows.append(("of", self.entries, ""))
        self.lists()
        builds = {(result["commit"], result["exe"]) for result in
                  results + (baseline["results"] if baseline is not None else [])}
        self.say("Built with (commit, executable): %s%s" % (
            ", ".join("%s %s" % build for build in sorted(builds)),
            "" if len(builds) == 1 else ". MORE THAN ONE: a function that ran in one is not shown to run in "
            "another"))
        self.say("(\"alone\": no other of the scenarios here%s runs them)"
                 % ("" if baseline is None else ", nor the baseline,"))
        self.say()
        self.table(rows)
        for result in results:
            if baseline is not None:
                self.names("%s adds to the baseline" % result["scenario"], ran[result["scenario"]] - before)
        others = set()
        for result in results:
            others |= set(result["others"])
        self.never(everything)
        self.say("", True)
        self.say("Recorded and in neither list: %d of the port's own and helpers, %d of the libraries'" % (
            len(others), len({a for result in results for a in result["libraries"]})), True)
        for name in sorted(others):
            self.say("  " + name, True)
        for address in sorted({a for result in results for a in result["unlisted entries"]}):
            self.say("  an entry in no list of functions: %s" % address, True)

    def changed(self, before, now, path):
        """What each scenario of a baseline starts and did not in another one, and the other way round."""
        self.say()
        self.say("Set against %s (%s, executable %s; this one: %s, %s):" % (
            path, before["when"], executables(before), now["when"], executables(now)))
        then = {result["scenario"]: self.ran(result) for result in before["results"]}
        today = {result["scenario"]: self.ran(result) for result in now["results"]}
        for name in sorted(set(then) | set(today)):
            if name not in then or name not in today:
                self.say("%-22s only in %s" % (name, "the other" if name in then else "this one"))
                continue
            more, fewer = today[name] - then[name], then[name] - today[name]
            self.say("%-22s %d in both, %d only now, %d only before" % (
                name, len(today[name] & then[name]), len(more), len(fewer)))
            for title, addresses in (("only now", more), ("only before", fewer)):
                for address in sorted(addresses):
                    f = self.game.functions[address]
                    self.say("    %-12s 0x%08X %-11s %s" % (title, address, f.kind, f.name))
        all_then, all_now = set().union(*then.values()), set().union(*today.values())
        self.say("%-22s %d in both, %d only now, %d only before" % (
            "all of them", len(all_now & all_then), len(all_now - all_then), len(all_then - all_now)))

    def write(self):
        with open(self.out, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(self.lines) + "\n")
        print("\n%s has all of it, with every name" % shown(self.out))


# ── The command ───────────────────────────────────────────────────────────────────────────────────────────

def executables(baseline):
    return ", ".join(sorted({result["exe"] for result in baseline["results"]}))


def put_aside(path, baseline, results):
    """Copies a baseline of another executable, and its report, beside the one that takes its place."""
    if baseline is None or executables(baseline) == executables({"results": results}):
        return
    kept = os.path.join(os.path.dirname(path), "baseline_%s" % executables(baseline).replace(", ", "_"))
    for found, copy in ((path, kept + ".json"), (os.path.splitext(path)[0] + ".txt", kept + ".txt")):
        if os.path.exists(found) and not os.path.exists(copy):
            shutil.copy2(found, copy)
    print("The baseline there was is kept as %s.json" % shown(kept))


def load_json(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="scenarios (tests/scenarios/NAME.txt; NAME can have folders); "
                                             "without any, the baseline's eleven")
    ap.add_argument("--repeat", type=int, default=1, metavar="N", help="run each one N times")
    ap.add_argument("--read", action="store_true", help="report from the results kept, without running")
    ap.add_argument("--keep", action="store_true",
                    help="with --read and no names: make the baseline of the eleven's results, when they were "
                         "taken in several turns")
    ap.add_argument("--records", action="store_true",
                    help="record and compare what each scenario's records line says too")
    ap.add_argument("--before", metavar="FILE",
                    help="with --read and no names: what the baseline changed from this other one")
    ap.add_argument("--minutes", type=float, metavar="N", help="start no scenario once N minutes have gone by")
    ap.add_argument("--check", action="store_true", help="only check the build")
    ap.add_argument("--no-reference", action="store_true", help="take a scenario that has no reference yet")
    ap.add_argument("--old-build", action="store_true", help="run a build older than its sources")
    ap.add_argument("--folder", default=FOLDER, help="where the build and the results are (%s)" % shown(FOLDER))
    args = ap.parse_args()
    args.folder = os.path.abspath(args.folder)
    if args.repeat < 1:
        ap.error("--repeat takes 1 or more")
    names = [name.replace("\\", "/") for name in args.names] or list(BASELINE)
    for name in names:
        if not args.check and not os.path.exists(os.path.join(scenario.SCENARIOS, name + ".txt")):
            ap.error("no scenario %s" % name)
    if len(set(names)) != len(names):
        ap.error("a scenario twice: --repeat runs each one several times")
    is_baseline = not args.names
    if args.keep and (not args.read or args.names):
        ap.error("--keep goes with --read and no names")
    if args.before and (not args.read or args.names):
        ap.error("--before goes with --read and no names")
    started = time.monotonic()
    baseline_path = os.path.join(args.folder, "baseline.json")
    try:
        game = Game()
        if not args.read:
            build = Build(args.folder)
            args.newer = newer_sources(build.exe)
            wrong = build.check(game)
            if wrong:
                raise Problem("the build cannot be trusted, %d faults:\n  %s" % (len(wrong), "\n  ".join(wrong[:40])))
            print("%s (%s): the %d functions of the game's are there, each with the recorder's call and its own "
                  "code,\nand so are the %d calls of one by another in the C" % (
                      shown(build.exe), build.md5, len(game.functions), build.calls_checked), flush=True)
            if args.newer:
                print("OLDER than %d of its sources: %s" % (len(args.newer), ", ".join(args.newer[:5])), flush=True)
            if args.check:
                return 0
            if args.newer and not args.old_build:
                raise Problem("build it again, or take it as it is with --old-build")
        pieces = game.pieces(os.path.join(args.folder, "pieces.json"))
        results, failed = [], []
        if not args.read:
            redirect(args.folder, build.exe)
        elif is_baseline and not args.keep:
            # the baseline's own results: the one kept of each scenario can be of a later run
            baseline = load_json(baseline_path)
            if baseline is None:
                raise Problem("there is no baseline yet")
            results, names = baseline["results"], []
        for name in names:
            if args.read:
                result = load_json(os.path.join(args.folder, "results", name + ".json"))
                if result is None:
                    failed.append(name)
                    print("%-20s no result is kept" % name)
                else:
                    results.append(result)
                continue
            if args.minutes and time.monotonic() - started > 60 * args.minutes:
                failed.append(name)
                print("%-20s not run: the %g minutes have gone by" % (name, args.minutes), flush=True)
                continue
            try:
                results.append(measure(name, args, build, game))
            except Problem as problem:
                failed.append(name)
                print("%-20s FAILED, nothing of it counted: %s" % (name, problem), flush=True)
        if failed:
            raise Problem("%d of %d scenarios are missing (%s), so there are no totals"
                          % (len(failed), len(names), ", ".join(failed)))
        baseline = None
        if is_baseline:
            if args.keep or not args.read:
                if len({result["exe"] for result in results}) > 1 or not all(r["reference"] for r in results):
                    raise Problem("a baseline is of one executable and of references, and these results are not: "
                                  "%s" % ", ".join("%s %s%s" % (r["scenario"], r["exe"], "" if r["reference"] else
                                                                " (no reference)") for r in results))
                put_aside(baseline_path, load_json(baseline_path), results)
                write_json(baseline_path, {"when": datetime.datetime.now().isoformat(" ", "seconds"),
                                           "results": results})
        else:
            baseline = load_json(baseline_path)
            if baseline is None:
                print("There is no baseline yet (the command without names makes it)")
        print()
        # (the baseline's has a file of its own, which a report of other scenarios does not replace)
        report = Report(game, pieces, os.path.join(args.folder, "baseline.txt" if is_baseline else "report.txt"))
        report.scenarios(results, baseline)
        if args.before:
            path = args.before if os.path.exists(args.before) else os.path.join(args.folder, args.before)
            before = load_json(path)
            if before is None:
                raise Problem("there is no %s" % shown(os.path.abspath(path)))
            report.changed(before, load_json(baseline_path), shown(os.path.abspath(path)))
        report.write()
    except Problem as problem:
        print("function_runs.py: %s" % problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
