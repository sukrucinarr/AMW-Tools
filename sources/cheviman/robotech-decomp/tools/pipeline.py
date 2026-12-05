"""
Name:        pipeline.py
Description: runs xboxrecomp's pipeline on the game's XBE, from parsing it to the generated C
Version:     0.2.0
Created:     25-10-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

Every output lands in this repo: analysis data under analysis/, generated C under
src/recomp/gen/, and in symbols/ what the game's runs reached through pointers
(icall_targets.json and icall_sites.json, which are in git: the feedback step adds
a run's dump to them). The toolkit clone and the extracted game folder are never
written to. The clone has to be the version xboxrecomp.txt names, unchanged.

    py -3 tools/pipeline.py              # all steps
    py -3 tools/pipeline.py recomp       # from that step on
    py -3 tools/pipeline.py --only abi   # just that step
    py -3 tools/pipeline.py --any-toolkit   # with whatever version is there
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANALYSIS = os.path.join(REPO, "analysis")
XBE = os.path.join(ANALYSIS, "default.xbe")
GAME_XBE = os.path.join(REPO, "game", "default.xbe")
GEN_DIR = os.path.join(REPO, "src", "recomp", "gen")
ICALL_DUMP = os.path.join(ANALYSIS, "icall_targets.dump")
ICALL_DB = os.path.join(REPO, "symbols", "icall_targets.json")
ICALL_SITES = os.path.join(REPO, "symbols", "icall_sites.json")
SEEDS = os.path.join(REPO, "symbols", "seed_functions.json")
COALESCE = os.path.join(REPO, "symbols", "coalesce.json")
PIN = os.path.join(REPO, "xboxrecomp.txt")


def toolkit_problem(toolkit):
    """Why the xboxrecomp clone is not the one xboxrecomp.txt names with nothing changed, or None (the
    build's cmake/check_xboxrecomp.cmake checks the same)."""
    pinned = dict(line.split() for line in open(PIN, encoding="utf-8") if line.startswith(("version ", "commit ")))

    def git(*args):
        return subprocess.run(["git", "-C", toolkit] + list(args), capture_output=True, text=True)
    # (a folder that is no clone, inside another repository, would give that repository's commit)
    found = git("rev-parse", "--show-prefix", "HEAD")
    if found.returncode:
        problem = "its version cannot be told: it has to be a git clone (%s)" % found.stderr.strip()
    elif found.stdout.strip() != pinned["commit"]:
        problem = "it is at %s" % found.stdout.strip()
    else:
        changed = git("status", "--porcelain", "--untracked-files=no").stdout.strip()
        problem = "it has changes:\n%s" % changed if changed else None
    if problem is None:
        return None
    return ("this project is run with xboxrecomp %s (%s) unchanged, and %s is not that: %s\n"
            "To get it:\n    git -C \"%s\" fetch --tags\n    git -C \"%s\" checkout %s\n"
            "To try another one all the same: --any-toolkit" % (
                pinned["version"], pinned["commit"], toolkit, problem, toolkit, toolkit, pinned["commit"]))


def steps():
    """(name, argv) pairs. An argv starting with "tools." is a toolkit module,
    run from the toolkit clone; anything else is a script of this repo."""
    disasm = os.path.join(ANALYSIS, "disasm")
    func_id = os.path.join(ANALYSIS, "func_id")
    abi = os.path.join(ANALYSIS, "abi")
    # Function starts the disassembler cannot find alone: the ones measured by
    # hand (symbols/seed_functions.json, each with why) and the ones the icall
    # feedback collects (symbols/icall_targets.json). Separate files, as the
    # toolkit asks.
    disasm_cmd = ["tools.disasm", XBE, "-o", disasm, "--force"]
    for seeds in (SEEDS, ICALL_DB):
        if os.path.exists(seeds):
            disasm_cmd += ["--seed-functions", seeds]
    return [
        ("parse", ["tools.xbe_parser", XBE, "--json", os.path.join(ANALYSIS, "default_analysis.json")]),
        # The indirect-call targets the game reached in its runs (the build
        # records them; main.c dumps them) join the database the disassembler
        # takes as function starts it cannot find by itself, and what each call
        # reached, the one the recompiler and tools/decompile.py read.
        ("feedback", ["tools.recomp.icall_feedback", "--db", ICALL_DB, "merge", ICALL_DUMP,
                      "--sites-db", ICALL_SITES]),
        ("disasm", disasm_cmd),
        ("names", [os.path.join(REPO, "tools", "apply_names.py")]),
        ("func_id", ["tools.func_id", XBE,
                     "--functions", os.path.join(disasm, "functions.json"),
                     "--strings", os.path.join(disasm, "strings.json"),
                     "--xrefs", os.path.join(disasm, "xrefs.json"),
                     "-o", func_id]),
        ("abi", ["tools.abi_analysis", XBE, "--disasm-dir", disasm, "--func-id-dir", func_id,
                 "--output-dir", abi]),
        # each function's file, from symbols/symbols.txt, where the recompiler
        # writes it into the function's header
        ("files", [os.path.join(REPO, "tools", "apply_files.py")]),
        # the functions written by hand in src/game/, which the recompiler leaves
        # out, and the ones src/recomp_manual.c wraps, in the recompiler's names
        ("hand", [os.path.join(REPO, "tools", "hand_functions.py")]),
        ("recomp", ["tools.recomp", XBE, "--all", "--split", "250", "--gen-dir", GEN_DIR,
                    "-o", os.path.join(ANALYSIS, "recomp"),
                    # functions the disassembler split at a false entry, made whole
                    "--coalesce-functions", COALESCE,
                    "--game-name", "Robotech: Battlecry",
                    "--disasm-dir", disasm, "--func-id-dir", func_id, "--abi-dir", abi,
                    "--icall-sites", ICALL_SITES,
                    "--exclude-manual", os.path.join(ANALYSIS, "recomp_manual.c"),
                    "--manual-functions", os.path.join(ANALYSIS, "hand_functions.json")]),
        # the recompiler cuts by count: the C goes to its files, with descriptions
        ("organize", [os.path.join(REPO, "tools", "organize_gen.py")]),
        # the structures and variables of symbols.txt, for the C written by hand
        ("header", [os.path.join(REPO, "tools", "symbols.py"), "header"]),
    ]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("start", nargs="?", help="step to start from")
    ap.add_argument("--only", help="run just this step")
    ap.add_argument("--toolkit", default=os.path.join(os.path.dirname(REPO), "xboxrecomp"),
                    help="xboxrecomp clone (default: ../xboxrecomp)")
    ap.add_argument("--any-toolkit", action="store_true",
                    help="run with whatever version of xboxrecomp is there, not the one xboxrecomp.txt names")
    args = ap.parse_args()
    problem = None if args.any_toolkit else toolkit_problem(args.toolkit)
    if problem:
        sys.exit(problem)

    names = [n for n, _ in steps()]
    first = args.only or args.start or names[0]
    if first not in names:
        sys.exit("unknown step '%s' (steps: %s)" % (first, ", ".join(names)))
    todo = [s for s in steps() if s[0] == args.only] if args.only else steps()[names.index(first):]

    os.makedirs(ANALYSIS, exist_ok=True)
    if not os.path.exists(XBE):
        shutil.copyfile(GAME_XBE, XBE)

    for name, cmd in todo:
        if name == "feedback" and not os.path.exists(ICALL_DUMP):
            print("== feedback: no dump yet, skipped", flush=True)
            continue
        print("== %s" % name, flush=True)
        t0 = time.time()
        if cmd[0].startswith("tools."):
            rc = subprocess.call([sys.executable, "-m"] + cmd, cwd=args.toolkit)
        else:
            rc = subprocess.call([sys.executable] + cmd + ["--toolkit", args.toolkit], cwd=REPO)
        print("== %s: exit %d in %.0fs" % (name, rc, time.time() - t0), flush=True)
        if rc:
            sys.exit(rc)


if __name__ == "__main__":
    main()
