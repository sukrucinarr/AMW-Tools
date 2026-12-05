"""
Name:        decompile.py
Description: the game's functions decompiled to C by arcade-decomp's decompiler (tools/core) through the
             x86 frontend (console-decomp's, tools/console/x86)
Version:     0.4.2
Created:     26-10-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

The recompiled C (xboxrecomp) runs the game an instruction at a time; this is its way to C a person reads:
the game's code lifted to the decompiler's IR, its stack turned into slots, its data flow and structure
found, and the C written from that. It grows a step at a time, each checked against the game:

    py -3 tools/decompile.py check      # lift every function of the game's code and follow its stack;
                                        # what does not lift yet, by reason
    py -3 tools/decompile.py analyse    # the data flow and the signatures of the functions whose calls
                                        # all go to functions lifted with their stack in slots
    py -3 tools/decompile.py write DIR  # their C, into DIR (not the build's)
    py -3 tools/decompile.py write DIR --only NAME,NAME   # only those functions decompiled (the ones
                                        # they call stay recompiled): to try a change of the tool on a few
    py -3 tools/decompile.py build      # their C into src/decompiled/, each in its recompiled version's
                                        # place (analysis/decompiled_functions.json: tools/hand_functions.py
                                        # hands them to the recompiler as the ones written by hand)
    py -3 tools/decompile.py subset LOW HIGH   # only the ones from LOW up to HIGH (hexadecimal), from
                                        # what build left in analysis/decompiled_cache.json

The functions of the XDK and Bink, and the ones written by hand (src/game/) or wrapped
(src/recomp_manual.c), are left as they are. The decompiled C calls them, and every other function that
stays recompiled (the x87's, the ones that call through a pointer...), as the recompiled code does: the
registers it reads in the globals, its arguments on the guest's stack (x86_call, src/decompiled/x86.h),
its results read back; what each reads, writes and takes is read from its machine code
(tools/console/x86/recompiled.py). A function that calls one whose effects that cannot say stays recompiled.

This is the game's part of the tool: which functions are the game's and which are left alone, the rounds
of the analysis, symbols.txt's names and structures, the files written. What of it names nothing of the
game is console-decomp's (tools/console/x86/driver.py: the data flow over the calls of recompiled code,
the summaries and signatures, NAME_entry).
"""
import argparse
import bisect
import glob
import collections
import hashlib
import json
import os
import pickle
import re
import sys
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "core"))
sys.path.insert(0, os.path.join(TOOLS, "console"))    # console-decomp: its x86 frontend
sys.path.insert(0, TOOLS)

from decompiler import cleanup, conditions, cpu, dataflow, expressions, knownbits, memory, pointers  # noqa: E402
from decompiler import preserved, signatures, stack, structure                                      # noqa: E402
from decompiler import emit as core_emit                                                            # noqa: E402
from decompiler.gotos import GotoError                                                              # noqa: E402
from v60 import ir                                                       # noqa: E402
from x86 import arguments, disassembler, function, lift, recompiled      # noqa: E402
from x86 import emit                                                     # noqa: E402
from x86.driver import Analysis, Flow, NoNames, call_results, called_from_outside, calls_of, classify  # noqa: E402
from x86.driver import deep, describe, entry_text, outside_signatures, outside_summary               # noqa: E402
from x86.driver import overlapping_slots, targets_of, typed_accesses, with_jit                       # noqa: E402
from x86.emit import REGISTER_GLOBALS                                    # noqa: E402
from x86.profile import ARG0, ARGUMENTS, EAX, FLOAT0, NAMES, X86         # noqa: E402

import hand_functions                                                    # noqa: E402
import symbols                                                           # noqa: E402

GAME_CODE_END = 0x00147000    # the game's and the engine's code; past it the C runtime and XAPI
NOT_FUNCTIONS = frozenset({0x000A85C3, 0x000C1C85})  # tail_jump_alias entries inside EntityAISetSlot and TextEntryScreen_StateMachine: no function
REPO = os.path.dirname(TOOLS)
BUILD_DIR = os.path.join(REPO, "src", "decompiled")
DECOMPILED_JSON = os.path.join(REPO, "analysis", "decompiled_functions.json")
DECOMPILED_SIGNATURES = os.path.join(REPO, "analysis", "decompiled_signatures.json")
DECOMPILED_CACHE = os.path.join(REPO, "analysis", "decompiled_cache.json")
ICALL_SITES = os.path.join(REPO, "symbols", "icall_sites.json")
REFUSED = os.path.join(REPO, "analysis", "refused_functions.json")   # the ones the C writer refused (write)
MANUAL = os.path.join(REPO, "src", "recomp_manual.c")


def game_entries(program):
    return sorted(entry for entry, (end, name, section) in program.functions.items()
                  if section == ".text" and entry < GAME_CODE_END)


def check():
    cpu.use(X86)
    sym = symbols.load()
    program = disassembler.Program(sym["func"])
    of_subject = left_alone(sym)[1]
    summaries = recompiled.Summaries(program, call_targets_seen(),
                                     lambda entry: of_subject(entry).startswith(("xdk/d3d8", "xdk/dsound")))
    builder = function.Builder(program, certain_icalls(program, summaries))
    reasons = collections.Counter()
    examples = {}
    lifted, stacked, instructions = {}, 0, 0
    entries = game_entries(program)
    for entry in entries:
        try:
            built = builder.build(entry)
        except lift.Unsupported as problem:
            reason = str(problem).split(" ", 1)[0] if " " in str(problem) else str(problem)
            key = classify(str(problem))
            reasons[key] += 1
            examples.setdefault(key, (entry, str(problem)))
            continue
        lifted[entry] = built
        instructions += sum(len(block.addresses) for block in built.blocks.values())
        try:
            stack.analyse(built)
            stacked += 1
        except stack.StackError as problem:
            key = "stack: " + str(problem).split(":")[0]
            reasons[key] += 1
            examples.setdefault(key, (entry, str(problem)))
    print("%d functions of the game's code: %d lift (%d instructions), %d with their stack followed"
          % (len(entries), len(lifted), instructions, stacked))
    for key, count in reasons.most_common():
        entry, text = examples[key]
        print("  %5d  %-40s e.g. %08X %s" % (count, key, entry, text[:70]))


def certain_icalls(program, summaries):
    """The calls through a pointer of the game's code whose drop is certain, from the summaries of the
    functions that make them (recompiled.py): {the call's address: (what it drops, the registers it reads,
    the words it is handed)}."""
    summaries.compute([entry for entry in game_entries(program)
                       if any(instruction.flow == disassembler.FLOW_CALL and not instruction.targets
                              for instruction in program.function(entry).instructions.values())])
    return {address: site for address, site in summaries.icalls.items() if site is not None}


# a comment of C, or a string or character literal (which a "//" inside it does not end)
COMMENT_OR_LITERAL = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)


def left_alone(sym):
    """The functions the decompiler leaves as they are: the XDK's and Bink's (by their files), and the ones
    written by hand or wrapped."""
    files = sorted(sym["files"])
    starts = [address for address, _, _ in files]
    names = {name: address for address, name in sym["func"].items()}
    found = set(hand_functions.hand_functions()[0])
    # and the ones the C written by hand calls as recompiled code (CALL(vcQuadtreeRemove, ...)), or the
    # bridges by name: in C they would need their calls changed
    written = set()
    paths = glob.glob(os.path.join(REPO, "src", "game", "**", "*.c"), recursive=True)
    for path in paths + glob.glob(os.path.join(REPO, "src", "*.c")):
        # but src/port_fixes.c: its NAME_port wraps the decompiled NAME (it calls NAME_entry, and
        # hand_functions.port_fixes asks that NAME be decompiled) and takes no function's place, so the
        # names it writes are no reason to leave a function recompiled (with it read, the seven it names
        # went back to the recompiled code and pipeline.py's hand step refused the file, 30-11-2026)
        if os.path.abspath(path) == os.path.abspath(hand_functions.PORT_FIXES):
            continue
        # nor the comments: a function one only mentions keeps its C (PadQueryCapabilities, in a comment of
        # src/input_bridge.c, would have gone back to the recompiled code at the next build, 30-11-2026)
        text = COMMENT_OR_LITERAL.sub(lambda part: " " if part.group(0).startswith("/") else part.group(0),
                                      open(path, encoding="utf-8", errors="replace").read())
        written |= set(re.findall(r"\b[A-Za-z_]\w*\b", text))
    found |= {address for name, address in names.items() if name in written}
    for name in re.findall(r"(?m)^\w[\w \*]*?\b(\w+)\s*\(void\)\s*$", open(MANUAL, encoding="utf-8").read()):
        if name in names:
            found.add(names[name])
    found |= NOT_FUNCTIONS

    def subject(address):
        position = bisect.bisect_right(starts, address) - 1
        return files[position][1] if position >= 0 else ""
    return found, subject


FRAME_REFUSED = set()  # the ones whose C the writer refused with a guest frame: all their stack in memory (write)
FRAMES = True          # --whole-stacks: a function that hands on the address of a local keeps all its stack in
                       # memory, as before 29-11-2026 (arguments.guest_frame)


def whole_stack(builder, entry, why):
    """'entry' lifted with its stack in memory whole (arguments.in_memory), as a function that hands on the
    address of a local was before arguments.guest_frame; 'why' it cannot have a guest frame goes with it
    (frame_fallback)."""
    built = builder.build(entry)
    stack.analyse(built)
    built.guest_frame = None
    built.frame_fallback = why
    return built


def lifted(program, chosen, skip=frozenset(), subject=None, icalls=None, whole=None):
    """The functions of 'chosen' (all of the game's code when None) lifted with their stack in slots:
    {entry: Function}, their stacks analysed; but for those in 'skip', and those 'subject' says are the
    XDK's or Bink's. 'icalls': the calls through a pointer the C can make (recompiled.py). One that hands
    on the addresses of its locals has its frame of locals in memory and the rest in slots
    (arguments.guest_frame), or, where that cannot be or 'whole' says why not ({entry: why}), all its
    stack in memory."""
    whole = whole or {}
    builder = function.Builder(program, icalls)
    slotted = {}
    for entry in game_entries(program) if chosen is None else sorted(chosen):
        if entry in skip or (subject is not None and subject(entry).startswith(("xdk/", "bink/"))):
            continue
        try:
            built = builder.build(entry)
        except lift.Unsupported:
            continue
        stack.analyse(built, addresses=FRAMES)
        if getattr(built, "frame_addresses", None):
            why = whole.get(entry) or ("the C writer refuses its guest frame" if entry in FRAME_REFUSED else None)                 or arguments.guest_frame(built)
            if why is None and overlapping_slots(built):
                why = "two of its slots share bytes"
            if why is not None:
                built = whole_stack(builder, entry, why)
        # a function whose stack stays in memory goes in too: the guest's, g_esp (arguments.in_memory)
        if not getattr(built, "memory_stack", False) and overlapping_slots(built):
            continue
        slotted[entry] = built
    return slotted


def call_targets_seen():
    """{call site: the functions a run saw a call through a pointer there reach} (xboxrecomp's icall
    feedback): recompiled.py takes what they drop."""
    if not os.path.exists(ICALL_SITES):
        return {}
    sites = json.load(open(ICALL_SITES))
    return {int(site, 16): [int(target, 16) for target in found["targets"] if int(target, 16) < 0xFE000000]
            for site, found in sites.items()}


def site_count(program, caller, return_address, summary):
    """How many words a call hands a function that counts its arguments by its callers (escapes): what the
    callee drops itself; else what the caller frees for it (recompiled.Scan.call_words: the first "add
    esp, N" or "pop" after the call that frees the call's first word, whatever calls come in between,
    less the words calls before it took); for a call from a function recompiled.py could not follow, the
    words it drops at once after the call (recompiled.dropped_at_once). None when the code does not
    say, or says fewer than the callee reads itself: nothing is guessed. (The words pushed since the
    call before were the count where no "add esp" followed the call at once, until 29-11-2026: they
    left out a word pushed before an earlier call, as the number in "push n; push 0x342; call
    StringTableGet; push eax; call vcStringManagerGetText; add esp, 8; push eax; push buffer; call
    crt_sprintf", and "CHAPTER %d" read its number from the buffer; they took a register saved for
    an argument; and the "add esp" right after a call, taken whole, handed the words of the calls
    before it too: vcObjectGet twelve words for its two.)"""
    if summary.drops:
        return summary.drops // 4
    summaries = SCANNED[0]
    words = summaries.words_at(return_address)
    if words is None and caller not in summaries.site_words:
        instructions = program.function(caller).instructions
        call = next((instruction for instruction in instructions.values()
                     if instruction.next == return_address and instruction.flow == disassembler.FLOW_CALL), None)
        words = recompiled.dropped_at_once(instructions, call) if call is not None else None
    return words if words is not None and words >= summary.arguments else None


def calls_problem(program, summaries, f, entry):
    """Why a function whose stack is in slots (all of it, or all but a guest frame) cannot hand one of
    its calls its arguments as values; None if it can. A callee that counts its arguments by its callers
    (crt_sprintf, GameObjectSendMessage) gets the words site_count says, and a call through a pointer
    that drops nothing the words recompiled.Scan.call_words says: where the code says neither
    (Summaries.icall_guessed has those calls through a pointer), nothing else is taken for them. With
    all its stack in memory the callee finds them where the original pushed them, whatever their
    number."""
    for block in f.blocks.values():
        for statement in block.statements:
            if not isinstance(statement, ir.Call):
                continue
            if statement.target is None:
                if statement.address is not None and statement.origin in summaries.icall_guessed:
                    return "calls through a pointer, the words it hands not known"
                continue
            callee = summaries.found.get(statement.target)
            if callee is not None and callee.escapes \
                    and site_count(program, entry, statement.return_address, callee) is None:
                return "calls a function that counts its arguments by its callers, with no count"
    return None


SCANNED = [None]    # the recompiled.Summaries of the analysis under way (analyse)


def escaping_calls(program, built, summaries):
    """{a call's return address: the words it hands the function it calls}, for the calls of the
    functions decompiled that count their arguments by their callers (calls_count): each call hands its
    own, a caller whose stack stays in memory takes no more from it (arguments.in_memory)."""
    sites = {}
    for entry, f in built.items():
        for block in f.blocks.values():
            for statement in block.statements:
                if isinstance(statement, ir.Call) and statement.target in built:
                    callee = summaries.found.get(statement.target)
                    if callee is not None and callee.escapes:
                        words = site_count(program, entry, statement.return_address, callee)
                        if words is not None:
                            sites[statement.return_address] = words
    return sites


def calls_count(program, summaries, entry, summary):
    """The most words a call of a function that counts its arguments by its callers hands it, each call's
    as site_count has it (GameObjectSendMessage's message and what goes with it): as many as its stack,
    in memory, takes; a word more is one it never looks at. None where a call does not say, a jump
    reaches the function, or a run saw it called through a pointer (a call no count covers)."""
    if not hasattr(calls_count, "seen"):
        calls_count.seen = {target for targets in call_targets_seen().values() for target in targets}
    if entry in calls_count.seen:
        return None
    callers = [caller for caller in program.callers.get(entry, ())]
    if not callers or any(caller not in program.functions for caller in callers):
        return None
    summaries.compute(callers)      # the words each call hands (Summaries.words_at)
    words = summary.arguments
    for caller in callers:
        for instruction in program.function(caller).instructions.values():
            if instruction.targets != (entry,):
                continue
            if instruction.flow != disassembler.FLOW_CALL:
                return None
            count = site_count(program, caller, instruction.next, summary)
            if count is None:
                return None
            words = max(words, count)
    return words


def outside_problem(program, builder, caller, target, return_address, summary, tail, memory=False):
    """Why the decompiled C cannot call 'target', a function left recompiled, from 'caller'; None if it can.
    'memory': the caller's stack stays in memory, where the arguments are already (no count needed)."""
    if summary is None or not summary.known:
        return "calls a function whose effects are not known"
    if builder.drops(target) != summary.drops:
        return "calls a function that drops otherwise than its returns say"
    if memory:
        return None
    if summary.arguments > ARGUMENTS:
        return "calls a function that takes too many arguments"
    if summary.escapes and (tail or site_count(program, caller, return_address, summary) is None):
        return "calls a function that counts its arguments by its callers, with no count"
    return None


class Typing(pointers.Program):
    """The core's pointer typing (tools/core/decompiler/pointers.py) over the functions decompiled: what
    a caller passes a function that stays recompiled goes nowhere, since there is no C of it to type.
    A pointer to a structure starts only where symbols.txt says a parameter is one (param ... STRUCT:
    the hints), or where a word is read through one from a field symbols.txt says points at a structure
    (pointer_fields: Entity_spec(entity) an EntitySpec), and stays in its function: the registers and
    stack slots it is copied to, unchanged or moved by a constant, point where it does, but a callee or a
    caller learns nothing of it (each says its own), and a register a call writes points at nothing after
    it. 'values' (tools/typed_values.py, set by the build) adds what symbols.txt says a handle resolves to
    (@STRUCT: the object GameObjectFromHandle and GameObjectLastObject give for it) and what a call hands
    back (ret lines)."""
    values = None

    def analyse(self, entry, record):
        if self.values is not None:
            self.values.enter(entry)
        super().analyse(entry, record)

    def note(self, statement, state, record, zeros=None):
        if self.values is None:
            return super().note(statement, state, record, zeros)
        self.values.note(statement, state, zeros)
        try:
            super().note(statement, state, record, zeros)
        finally:
            self.values.hide_last()

    def tell_callee(self, target, state):
        if target in self.functions:
            super().tell_callee(target, {index: pointers.UNKNOWN if kind[0] in pointers.STRUCTS else kind
                                         for index, kind in state.items()})

    def tell_callers(self, entry, kinds):
        super().tell_callers(entry, {index: pointers.UNKNOWN if kind[0] in pointers.STRUCTS else kind
                                     for index, kind in kinds.items()})

    def step(self, statement, state, zeros, record):
        held = self.values.before(statement, state, zeros) if self.values is not None else None
        try:
            super().step(statement, state, zeros, record)
        finally:
            if self.values is not None:
                self.values.hide_last()
        if isinstance(statement, (ir.Call, ir.Effect)):
            for variable in self.flow.statement_writes(statement):
                if variable[0] == "r" and state.get(variable[1], pointers.UNKNOWN)[0] in pointers.STRUCTS:
                    del state[variable[1]]
        if held is not None:
            self.values.after(statement, state, held)


PARAM_STRUCTS_REFUSED = os.path.join(REPO, "analysis", "param_structs_refused.txt")


def param_struct_hints(sym, names, built, found):
    """symbols.txt's param lines with a STRUCT: {entry: {register: (struct, 0)}} for the typing, and the
    lines refused, (function, register, struct, why): a function the decompiler does not write, a register
    its signature does not take, a structure symbols.txt does not declare."""
    by_name = {name: entry for entry, name in names.items()}
    registers = {name: index for index, name in NAMES.items()}
    hints, refused = {}, []
    for (function, register), struct in sorted(sym["param_structs"].items()):
        entry = by_name.get(function)
        if not sym["structs"].get(struct, {}).get("size"):
            refused.append((function, register, struct, "no struct line for %s" % struct))
        elif entry is None or entry not in built:
            refused.append((function, register, struct, "not decompiled" if function in sym["func"].values()
                            else "no function of symbols.txt"))
        elif ("r", registers[register]) not in found[entry].params:
            refused.append((function, register, struct, "its signature does not take %s (it takes %s)" % (
                register, ", ".join(NAMES[value[1]] for value in sorted(found[entry].params) if value[0] == "r"))))
        else:
            hints.setdefault(entry, {})[registers[register]] = pointers.link_kind(struct)
    return hints, refused


SITES = 0x00F00000     # where the calls of a function that counts its arguments by its callers go, one each


def analyse(quiet=False, for_build=False, refused=frozenset()):
    """The functions decompiled, their data flow solved: (program, built, flow, found). A function goes in
    when it lifts with its stack in slots and each function it calls is decompiled too or stays
    recompiled with its effects known (recompiled.py); a call of one of those is a call of the recompiled
    code (emit.py). flow.outside: the functions called that stay recompiled, by their summaries;
    flow.aliases: for a call of one that counts its arguments by its callers, the target of its own
    (SITES up) that stands for it, and the function. 'refused': the ones the C writer refused, which stay
    recompiled (write)."""
    cpu.use(X86)
    dataflow.configure()
    dataflow.HANDLER_SLOTS = (None,)    # no object loop calls handlers through a field of its objects
    signatures.CONTEXT = (stack.MEMORY_SP,)      # the guest's SP, g_esp, where a stack stays in memory
    sym = symbols.load()
    names = sym["func"]
    program = disassembler.Program(names)
    alone, of_subject = left_alone(sym)
    skip, subject = (alone | refused, of_subject) if for_build else (frozenset(), None)
    summaries = recompiled.Summaries(program, call_targets_seen(),
                                     lambda entry: of_subject(entry).startswith(("xdk/d3d8", "xdk/dsound")))
    SCANNED[0] = summaries
    builder = function.Builder(program)
    icalls = certain_icalls(program, summaries)
    chosen = None
    if ONLY:
        by_name = {name: entry for entry, name in names.items()}
        missing = [name for name in ONLY if name not in by_name]
        if missing:
            raise SystemExit("no function of symbols.txt: " + ", ".join(missing))
        chosen = {by_name[name] for name in ONLY}
    whole = {}          # the ones whose guest frame a call of theirs cannot have, and why: all their stack in memory
    frame_builder = function.Builder(program, icalls)
    ANALYSIS_SECONDS.clear()
    mark = [time.time()]

    def spent(name):
        now = time.time()
        ANALYSIS_SECONDS[name] += now - mark[0]
        mark[0] = now
    spent("its start")
    while True:
        ANALYSIS_SECONDS["rounds"] += 1
        built = lifted(program, chosen, skip, subject, icalls, whole)
        spent("lifting")
        taken = {}      # the words of arguments a function whose stack stays in memory lays out
        changed = True
        while changed:
            changed = False
            calls = {entry: calls_of(f) for entry, f in built.items()}
            summaries.compute(set(built) | {target for found, _ in calls.values() for target, _ in found}
                              | {target for _, tails in calls.values() for target in tails})
            for entry, (found, tails) in calls.items():
                # its own machine code has to come out even too: a piece of another function's code the
                # disassembler took for one (sub_0001166C, "pop edi" of a register its jumper saved, then
                # "ret") does not, and its C would leave ESP where the original does not
                own = summaries.found.get(entry)
                memory = getattr(built[entry], "memory_stack", False)
                problems = ["is no function of its own"] if own is None or not own.known or \
                    own.drops != builder.drops(entry) else []
                # one whose stack stays in memory takes as many arguments as its machine code reads; one
                # that counts them by its callers, as many as the most a call of it hands it
                if getattr(built[entry], "memory_stack", False) and own is not None and own.known:
                    words = calls_count(program, summaries, entry, own) if own.escapes else own.arguments
                    if words is None or words > ARGUMENTS:
                        problems.append("counts its arguments by its callers, its stack in memory")
                    else:
                        taken[entry] = words
                problems += [outside_problem(program, builder, entry, target, address, summaries.found.get(target), False, memory)
                             for target, address in found if target not in built]
                problems += [outside_problem(program, builder, entry, target, None, summaries.found.get(target), True, memory)
                             for target in tails if target not in built]
                if not any(problems) and not memory:
                    problems.append(calls_problem(program, summaries, built[entry], entry))
                if any(problems) and getattr(built[entry], "guest_frame", None) is not None:
                    # a call its slots cannot hand the arguments of (a function that counts them by its
                    # callers, with no count): its stack in memory whole, as before, where they are
                    whole[entry] = next(problem for problem in problems if problem)
                    built[entry] = whole_stack(frame_builder, entry, whole[entry])
                    changed = True
                elif any(problems):
                    del built[entry]
                    changed = True
        spent("the calls' summaries")
        # the calls of the ones that count their arguments by their callers, each a target of its own
        aliases, outside_counts, indirect = {}, {}, {}
        for entry, f in built.items():
            memory = getattr(f, "memory_stack", False)
            for block in f.blocks.values():
                for statement in block.statements:
                    if isinstance(statement, ir.Call) and statement.target is None and statement.address is not None:
                        # a call through a pointer, a target of its own: the convention of code the compiler
                        # cannot see (recompiled.py), its arguments the words it is handed
                        drops, reads, words = icalls[statement.origin]
                        alias = SITES + len(aliases) + len(indirect)
                        indirect[alias] = statement.origin
                        summaries.found[alias] = recompiled.Summary(reads, recompiled.UNSEEN_CALLS_WRITE,
                                                                    recompiled.UNSEEN_CALLS_WRITE, 0 if memory else words,
                                                                    drops)
                        outside_counts[alias] = 0 if memory else words
                        statement.target = alias
                    elif isinstance(statement, ir.Call) and statement.target not in built:
                        summary = summaries.found[statement.target]
                        if memory:
                            # from a function whose stack stays in memory: its arguments are there already
                            alias = SITES + len(aliases) + len(indirect)
                            aliases[alias] = statement.target
                            outside_counts[alias] = 0
                            statement.target = alias
                        elif summary.escapes:
                            alias = SITES + len(aliases) + len(indirect)
                            aliases[alias] = statement.target
                            outside_counts[alias] = max(summary.arguments,
                                                        site_count(program, entry, statement.return_address, summary))
                            statement.target = alias
                        else:
                            outside_counts[statement.target] = summary.arguments
                if isinstance(block.end, ir.TailCall) and block.end.target not in built:
                    if memory:
                        alias = SITES + len(aliases) + len(indirect)
                        aliases[alias] = block.end.target
                        outside_counts[alias] = 0
                        block.end.target = alias
                    else:
                        outside_counts[block.end.target] = summaries.found[block.end.target].arguments
        in_memory = {entry: taken.get(entry, summaries.found[entry].arguments) for entry, f in built.items()
                     if getattr(f, "memory_stack", False)}
        counts = arguments.counts(built, outside_counts, in_memory)
        try:
            arguments.rewrite(built, {**outside_counts, **counts}, escaping_calls(program, built, summaries))
        except arguments.Straddles as problem:
            raise SystemExit(str(problem))
        spent("the arguments")
        float_returns = {target for target in outside_counts
                         if builder.x87.effect(aliases.get(target, target)) == (0, 1)}
        flow = Flow(built, Analysis(), {target: outside_summary(summaries.found[aliases.get(target, target)], count,
                                                                target in float_returns)
                                        for target, count in outside_counts.items()})
        flow.float_returns = float_returns
        flow.icalls = indirect      # a call through a pointer's target of its own -> the call's address
        flow.float_results = {entry for entry in built if builder.x87.effect(entry) == (0, 1)}
        flow.aliases = aliases
        flow.recompiled = summaries
        # a function the recompiled code calls (or nothing does) takes all it reads, and hands back EAX, as
        # the original leaves it for the recompiled callers; one that hands back a float, that float alone:
        # of the 1008 calls of those in the game, none reads EAX after it before writing it (one of the C
        # runtime's, crt_fload_withFB, which hands back EAX too, past the game's code)
        signatures.OPEN = {entry for entry in built if called_from_outside(program, entry, built)}
        flow.declared = {entry: {FLOAT0} if entry in flow.float_results else {EAX} for entry in signatures.OPEN}
        # one whose stack stays in memory leaves the guest's SP where it found it, which every caller
        # counts on whether it reads it or not: its pops and the putting back of its frame stay
        for entry, f in built.items():
            if getattr(f, "memory_stack", False) or getattr(f, "guest_frame", None) is not None:
                flow.declared.setdefault(entry, set()).add(stack.MEMORY_SP)
        spent("the flow set up")
        flow.solve()
        spent("the data flow, first")
        # between these solves only the functions found to save a register and put it back change (their
        # 'preserved', which their own summary reads): the rest stands from the solve before (Flow.solve)
        flow.carry = True
        while True:
            newly = {entry for entry, f in built.items() if preserved.analyse(f, flow.call_writes)}
            if not newly:
                break
            ANALYSIS_SECONDS["solves for the preserved"] += 1
            flow.touched |= newly
            flow.solve()
        flow.carry = False
        spent("the preserved registers")
        changed = sum(conditions.recover(f, flow) for f in built.values())
        if changed:
            flow.reset()
            flow.solve()
        spent("the conditions")
        found = signatures.compute(flow)
        spent("the signatures")
        flow.conditions_recovered = changed
        # a flag read after a call of a recompiled function, which the C does not hand back: the caller
        # stays recompiled, and the analysis goes again without it
        flagged = {entry for entry in built for call, live in flow.live_after_calls(entry)
                   if call.target in flow.outside and any(variable[0] == "f" for variable in live)}
        if not flagged:
            break
        chosen = set(built) - flagged
    outside_signatures(flow, built, found)
    ANALYSIS_SECONDS["functions gone through"] = flow.gone_through
    # what writes the C from here (pointers.py, emit.py) looks a callee up among the summaries; the
    # analysis, which works the summaries of its own functions out, is done
    for target, summary in flow.outside.items():
        flow.summaries.setdefault(target, summary)
    if quiet:
        return program, built, flow, found
    print("%d functions analysed, %d conditions recovered" % (len(built), changed))
    for entry in list(built)[:0] + [e for e in built if e in names][:25]:
        signature = found[entry]
        print("  %-28s args %d  in %s  out %s" % (names.get(entry, "%08X" % entry), counts[entry],
                                                 describe(signature.params), describe(signature.results)))
    return program, built, flow, found


def pointer_fields(sym):
    """{(struct, offset): (the structure it points at, 32)}: the u32 fields symbols.txt says point at a
    structure (field ... u32 STRUCT), for the typing (pointers.TARGETS): a word read from one through a
    pointer the typing knows points at that structure (Entity_spec(entity) is an EntitySpec). A structure
    has the fields of the one it extends too, where it names none there."""
    found = {}

    def walk(owner, name, start, size, depth):
        # the fields of 'name' at 'start' bytes into a record of 'owner', and those of the records in place
        # in it (field ... INNER, INNER[N]: an EntitySpec embedded in a VeritechModel)
        seen, at = set(), name
        while at in sym["structs"] and at not in seen:
            seen.add(at)
            for field in sym["structs"][at]["fields"]:
                points, offset = field.get("points"), start + field["offset"]
                if points and field["type"] == "u32" and sym["structs"].get(points, {}).get("size") \
                        and offset < size:
                    found.setdefault((owner, offset), (points, 32))
                if field.get("embed") and depth < 8:
                    kind, count = symbols.field_shape(field)
                    one = sym["structs"].get(kind, {}).get("size", 0)
                    for number in (range(count if count and count > 0 else 1) if one else ()):
                        walk(owner, kind, offset + number * one, size, depth + 1)
            at = sym["structs"][at].get("base")
    for name, st in sym["structs"].items():
        walk(name, name, 0, st.get("size", 0), 0)
    return found


PARAM_FLOW = os.path.join(REPO, "analysis", "param_flow.json")
PARAM_MARK = "param@"     # the structure the flow's typing gives a parameter symbols.txt types as none


class FlowTyping(Typing):
    """The typing again, for tools/infer_param_structs.py only (what it finds goes nowhere in the C): each
    parameter symbols.txt gives no structure points at one of its own, PARAM_MARK + entry + register, as
    large as the memory, so that its function's reads through it, wherever it is copied to or moved by a
    constant, are the offsets it is read at, and a call that hands it on unchanged says so. The calls'
    arguments are noted as the caller knows them (sites), and the parameters a function compares with
    'last' (GameObjectLastHandle's address): a handle, no pointer."""

    def __init__(self, *arguments, last=None):
        super().__init__(*arguments)
        self.sites, self.compared, self.last = [], set(), last
        self.current, self.tail = None, None

    def analyse(self, entry, record):
        self.current = entry
        super().analyse(entry, record)

    def noted(self, targets, origin, state):
        # (once for each call: the pass that notes the accesses, not the ones that work the kinds out)
        for target in targets:
            signature = self.signatures.get(target)
            for value in (sorted(signature.params, key=repr) if signature is not None else ()):
                kind = state.get(value[1]) if value[0] == "r" else None
                if kind is not None and kind not in (pointers.UNKNOWN, pointers.CONFLICT):
                    self.sites.append((self.current, origin, target, value[1], kind[0], kind[1]))

    def step(self, statement, state, zeros, record):
        if record is not None and isinstance(statement, ir.Call) and statement.slot is None:
            self.noted(self.flow.call_targets(statement), getattr(statement, "origin", None), state)
        super().step(statement, state, zeros, record)

    def note(self, statement, state, record, zeros=None):
        super().note(statement, state, record, zeros)
        if isinstance(statement, ir.TailCall):
            self.noted([statement.target], getattr(statement, "origin", None), state)
        if self.last is None:
            return
        for expression in ir.statement_expressions(statement):
            for node in ir.walk(expression):
                if isinstance(node, ir.Op) and any(isinstance(arg, ir.Load) and isinstance(arg.address, ir.Const)
                                                   and arg.address.value == self.last for arg in node.args):
                    for arg in node.args:
                        kind = pointers.kind_of(arg, state, {})
                        if kind is not None and kind[0].startswith(PARAM_MARK) and kind[1] == 0:
                            self.compared.add(kind[0])
                        elif kind is not None and kind[0] in pointers.STRUCTS and kind[1] == 0:
                            self.compared.add((self.current, kind[0]))    # (a structure, by its function)


def param_flow(sym, names, built, flow, found, results, targets, hints, program, values=None):
    """analysis/param_flow.json, what tools/infer_param_structs.py reads: every parameter of the functions
    decompiled (its structure, if symbols.txt gives one; else the offsets and widths its function reads
    and writes through it, and whether it compares it with GameObjectLastHandle), and every argument a
    call hands a callee that the caller's typing knows: a structure and how far into it, a parameter of
    the caller's own (PARAM_MARK), a constant, a small number (offset)."""
    marks = {}
    flow_hints = {entry: dict(kinds) for entry, kinds in hints.items()}
    for entry in built:
        for value in found[entry].params:
            if value[0] == "r" and value[1] not in flow_hints.get(entry, {}):
                name = "%s%08X@%d" % (PARAM_MARK, entry, value[1])
                marks[name] = (entry, value[1])
                flow_hints.setdefault(entry, {})[value[1]] = (name, 0)
    real = dict(pointers.STRUCTS)
    pointers.STRUCTS = dict(real, **{name: 0x100000 for name in marks})
    last = next((address for address, var in sym["vars"].items() if var["name"] == "GameObjectLastHandle"), None)
    typing = FlowTyping(built, flow, found, results, (), targets,
                        values.with_hints(flow_hints) if values is not None else flow_hints, {}, last=last)
    typing.values = values
    _, accesses = typing.run()
    pointers.STRUCTS = real

    def name_of(entry):
        if entry in names and names[entry] != "x86_icall":
            return names[entry]
        real = flow.aliases.get(entry, entry)
        return program.functions[real][1] if real in program.functions else "%08X" % entry
    reads = collections.defaultdict(collections.Counter)
    for struct, offset, bits in accesses:
        if struct in marks:
            reads[struct][(offset, bits)] += 1
    params = []
    for entry in sorted(built):
        for value in sorted(found[entry].params):
            if value[0] != "r":
                continue
            mark = "%s%08X@%d" % (PARAM_MARK, entry, value[1])
            hinted = hints.get(entry, {}).get(value[1])
            params.append({"function": names[entry], "register": NAMES[value[1]],
                           "struct": hinted[0] if hinted else None, "mark": None if hinted else mark,
                           "reads": [[offset, bits, count] for (offset, bits), count in sorted(reads[mark].items())],
                           "compared_with_last_handle": mark in typing.compared if not hinted
                           else (entry, hinted[0]) in typing.compared})
    sites = []
    for caller, origin, target, index, kind, offset in typing.sites:
        if kind in marks:
            entry, register = marks[kind]
            kind = ["param", names[entry], NAMES[register]]
        else:
            kind = [kind]
        sites.append({"caller": names[caller], "at": origin, "callee": name_of(target),
                      "decompiled": target in built, "place": NAMES.get(index, "r%d" % index),
                      "kind": kind, "offset": offset})
    with open(PARAM_FLOW, "w") as out:
        json.dump({"params": params, "sites": sites}, out)
    print("  the parameters' flow: %d parameters, %d of them without a structure; %d arguments known at the "
          "calls (%s)" % (len(params), len(marks), len(sites), os.path.relpath(PARAM_FLOW, REPO)))


def file_header(name, description):
    return ("/**\n *    Name:        %s\n *    Description: %s\n *    Version:     0.1.0\n"
            " *    Created:     26-10-2026\n *    Modified:    26-10-2026\n *    Author:      Sebastian Toyos\n"
            " *\n *    Written by tools/decompile.py: edit the tool or symbols/symbols.txt, never this file.\n */\n"
            % (name, description))


def write(out_dir, for_build=False):
    """The C of the functions decompiled into out_dir. For the build, a function the C writer refuses
    goes back to the recompiled code and the analysis goes again without it, so that its callers call it
    as they call the recompiled code: in the build they were written calling its C, and would go out with
    it, and theirs with them (sub_0001D1A0, which copies a structure onto the stack for its callee,
    took 459 functions with it). The ones refused are kept (analysis/refused_functions.json), so that the
    next build starts without them instead of going through the analysis twice; with the file gone, every
    function is tried again."""
    refused = frozenset()
    if for_build and os.path.exists(REFUSED):
        refused = frozenset(int(address, 16) for address in json.load(open(REFUSED)))
        print("%d functions the C writer refused in an earlier build, left recompiled (%s)"
              % (len(refused), os.path.relpath(REFUSED, REPO)))
    while True:
        found = write_once(out_dir, for_build, refused)
        if not found:
            break
        # one with a guest frame goes back to its stack in memory whole, as before it, not to the recompiled code
        framed = found & GUEST_FRAMES
        FRAME_REFUSED.update(framed)
        print("%d functions the C writer refuses, back to the recompiled code (%d of them with a guest frame, "
              "back to their stack in memory whole instead): the analysis again" % (len(found), len(framed)))
        refused |= found - framed
    if for_build:
        with open(REFUSED, "w") as out:
            json.dump(["0x%08X" % address for address in sorted(refused)], out, indent=1)


ANALYSIS_KEPT = os.path.join(REPO, "analysis", "decompile_analysis.pickle")
FRESH = False   # --fresh: the analysis again, whatever is kept
ONLY = None     # --only: the names of the only functions decompiled (write)


def analysis_key(for_build, refused):
    """A hash of all the analysis is worked out from: the XBE and what the disassembler found in it, the
    functions' names and files, the ones left to the recompiled code (written by hand, refused), the calls
    through a pointer the runs saw, and the code that does the analysis. symbols.txt's variables,
    structures, fields and comments are not in it, nor the code that only writes the C (tools/console/x86/emit.py,
    the core's emit.py and cprint.py): a change of those leaves the analysis as it was."""
    digest = hashlib.sha256()
    tools = os.path.dirname(os.path.abspath(__file__))
    writing = {os.path.join(tools, "console", "x86", "emit.py"), os.path.join(tools, "core", "decompiler", "emit.py"),
               os.path.join(tools, "core", "decompiler", "cprint.py")}
    # of this file, what the analysis is made of: all of it down to where the writing of the C starts
    own = open(os.path.abspath(__file__), encoding="utf-8").read()
    digest.update(own[:own.index("\ndef pointer_fields(")].encode())
    paths = [os.path.join(tools, "hand_functions.py"), os.path.join(tools, "symbols.py")]
    for folder in (("console", "x86"), ("core", "decompiler"), ("core", "v60")):
        paths += sorted(glob.glob(os.path.join(tools, *folder, "*.py")))
    paths += [disassembler.XBE, disassembler.ANALYSIS_JSON, disassembler.FUNCTIONS, ICALL_SITES, MANUAL,
              recompiled.KERNEL_BRIDGE]
    paths += sorted(glob.glob(os.path.join(REPO, "src", "game", "**", "*.c"), recursive=True))
    paths += sorted(glob.glob(os.path.join(REPO, "src", "*.c")))
    for path in paths:
        if path in writing:
            continue
        digest.update(os.path.relpath(path, REPO).encode())
        digest.update(open(path, "rb").read() if os.path.exists(path) else b"(none)")
    sym = symbols.load()
    digest.update(repr((sorted(sym["func"].items()), sorted(sym["files"]), sorted(hand_functions.hand_functions()[0]),
                        for_build, sorted(refused), sys.version_info[:2], FRAMES, sorted(FRAME_REFUSED))).encode())
    return digest.hexdigest()


def kept_analysis(for_build, refused):
    """analyse's result, from the file the build before left if nothing it is worked out from has changed
    (analysis_key); else worked out and left there. The file is this tool's own, written and
    read on this machine in analysis/ (pickle runs what a file says: never one from elsewhere). (program,
    built, flow, found, whether it was read)."""
    if ONLY:        # (a few functions, to try a change on: worked out each time, kept nowhere)
        program, built, flow, found = analyse(quiet=True, for_build=for_build, refused=refused)
        return program, built, flow, found, False
    key = analysis_key(for_build, refused)
    if not FRESH and os.path.exists(ANALYSIS_KEPT):
        try:
            with open(ANALYSIS_KEPT, "rb") as kept:
                if pickle.load(kept) == key:
                    built, flow, found, opened = deep(lambda: pickle.load(kept))
                    # what analyse sets up before its work, which the writing of the C counts on too
                    cpu.use(X86)
                    dataflow.configure()
                    dataflow.HANDLER_SLOTS = (None,)
                    signatures.CONTEXT = (stack.MEMORY_SP,)
                    signatures.OPEN = opened
                    return disassembler.Program(symbols.load()["func"]), built, flow, found, True
        except Exception as problem:    # a file cut short, or of another version of the code: the analysis again
            print("  the analysis kept could not be read (%s): worked out again" % type(problem).__name__)
    program, built, flow, found = analyse(quiet=True, for_build=for_build, refused=refused)
    flow.forget()       # what the solves kept for themselves: nothing the writing of the C reads
    summaries, flow.recompiled = flow.recompiled, None      # the disassembler's own objects do not go in a file
    try:
        with open(ANALYSIS_KEPT + ".part", "wb") as kept:
            pickle.dump(key, kept, protocol=pickle.HIGHEST_PROTOCOL)
            deep(lambda: pickle.dump((built, flow, found, signatures.OPEN), kept, protocol=pickle.HIGHEST_PROTOCOL))
        os.replace(ANALYSIS_KEPT + ".part", ANALYSIS_KEPT)
    except Exception as problem:
        print("  the analysis could not be kept (%s: %s)" % (type(problem).__name__, str(problem)[:120]))
    flow.recompiled = summaries
    return program, built, flow, found, False


ANALYSIS_SECONDS = collections.Counter()    # what each part of analyse took the last time, and its rounds
GUEST_FRAMES = set()    # the functions of the last write_once with a guest frame (arguments.guest_frame)
def write_once(out_dir, for_build, refused):
    """write's round: the functions the C writer refused, for the build, before anything is written;
    else nothing. (The writing shared among processes was tried, 11-11-2026, and left out: each had to
    tidy and type every function before writing its share, six at once ran slower than one, and a
    prototype's parameter widths are only known to the process that wrote the function.)"""
    # how long each stage takes, for the build's last line: where its half hour goes
    clock, stages = [time.time()], []

    def stage(name):
        now = time.time()
        stages.append("%s %.0f s" % (name, now - clock[0]))
        clock[0] = now
    program, built, flow, found, read = kept_analysis(for_build, refused)
    stage("the analysis read from the build before" if read else
          "the analysis (%s)" % ", ".join("%s %.0f" % item for item in ANALYSIS_SECONDS.items()))
    GUEST_FRAMES.clear()
    GUEST_FRAMES.update(entry for entry, f in built.items() if getattr(f, "guest_frame", None) is not None)
    fallbacks = collections.Counter(getattr(f, "frame_fallback", None) for f in built.values()
                                    if getattr(f, "frame_fallback", None))
    print("  stacks: %d functions with a guest frame of locals, %d with all their stack in memory (%d of them "
          "for want of a guest frame: %s)" % (
              sum(1 for f in built.values() if getattr(f, "guest_frame", None) is not None),
              sum(1 for f in built.values() if getattr(f, "memory_stack", False)), sum(fallbacks.values()),
              "; ".join("%s %d" % item for item in fallbacks.most_common()) or "none"))
    sym = symbols.load()
    names = {entry: program.functions[entry][1] for entry in built}
    # a function called that stays recompiled, by the name the recompiled code calls it by: the entry of
    # one written by hand, the recompiled function's own name
    hand = hand_functions.hand_functions()[0]
    for target in flow.outside:
        if target in flow.icalls:
            names[target] = "x86_icall"     # a call through a pointer (emit.py)
            continue
        real = flow.aliases.get(target, target)
        names[target] = hand[real][0] if real in hand and real not in built else program.functions[real][1]
    arguments_by_value = {}
    for entry, signature in found.items():
        registers = {value[1] for value in signature.params - signature.results if value[0] == "r"}
        returned = next(iter(signature.results)) if len(signature.results) == 1 else None
        if returned is not None and returned[0] == "r" and returned in signature.params:
            registers.add(returned[1])
        arguments_by_value[entry] = registers
    whole = set(signatures.CONTEXT)     # global variables in C: the guest's SP, g_esp
    live_after, live_at_start = {}, {}
    for entry, f in built.items():
        after, start = cleanup.eliminate(flow, f, found[entry].results, signatures.CONTEXT, arguments_by_value)
        expressions.tidy(f, flow, after, whole)
        results_of_calls = call_results(f, found, flow)
        if expressions.propagate_constants(f, results_of_calls, signatures.CONTEXT):
            after, start = cleanup.eliminate(flow, f, found[entry].results, signatures.CONTEXT, arguments_by_value)
            expressions.tidy(f, flow, after, whole)
        if expressions.inline_registers(f, flow, after, whole):
            expressions.simplify_function(f)
        if expressions.switch_values(f, flow):
            after, start = cleanup.eliminate(flow, f, found[entry].results, signatures.CONTEXT, arguments_by_value)
            expressions.tidy(f, flow, after, whole)
        knownbits.simplify(f, found[entry], signatures.CONTEXT, results_of_calls)
        expressions.simplify_function(f)
        live_after[entry], live_at_start[entry] = after, start
    stage("each function tidied")
    emit.use_memory_map()
    known = NoNames()
    # what symbols.txt says a parameter points at (param ... STRUCT), for the typing to follow in its function
    hints, refused_structs = param_struct_hints(sym, names, built, found)
    pointers.STRUCTS = {name: st["size"] for name, st in sym["structs"].items() if st.get("size")}
    # what a handle resolves to and what a call hands back (param, field, var ... @STRUCT; ret lines)
    import typed_values     # (here, not at the top: what this file is before NoNames is the analysis' key)
    values = typed_values.Values(sym, program, flow, built, found)
    typing = Typing(built, flow, found, {entry: call_results(f, found, flow) for entry, f in built.items()},
                    (), pointer_fields(sym), values.with_hints(hints), {})
    typing.values = values
    fields, accesses = typing.run()
    struct_hits = typed_accesses(fields)
    accesses = [access for access in accesses if access[0] not in pointers.STRUCTS]
    if for_build:
        # (the same typing with a structure of its own for every parameter symbols.txt types as none, for
        # tools/infer_param_structs.py: analysis/param_flow.json)
        param_flow(sym, names, built, flow, found, {entry: call_results(f, found, flow) for entry, f in built.items()},
                   pointer_fields(sym), hints, program, values)
    pointers.STRUCTS = {}
    with open(PARAM_STRUCTS_REFUSED, "w", encoding="utf-8", newline="\n") as out:
        out.write("".join("param  %s  %s  ...  %s  # refused: %s\n" % line for line in refused_structs))
        out.write("".join("%s  %s  # refused: %s\n" % (kind, "  ".join(words), why)
                          for kind, words, why in values.refused))
    print("  param structures: %d parameters followed, %d accesses through them in %d functions; %d refused%s" % (
        sum(len(found_) for found_ in hints.values()), sum(len(found_) for found_ in struct_hits.values()),
        len(struct_hits), len(refused_structs),
        " (%s)" % os.path.relpath(PARAM_STRUCTS_REFUSED, REPO) if refused_structs else ""))
    print("  handles and results: %d handle parameters, %d handle fields, %d words of handle variables, %d ret "
          "lines; %d refused" % (values.params, len(values.fields), len(values.variables), values.rets,
                                 len(values.refused)))
    stage("the typing")
    named = memory.Memory(known, memory.accesses_of(built.values()), {})
    always = {entry: set(summary.always) for entry, summary in list(flow.summaries.items()) + list(flow.outside.items())}
    emitter = emit.X86Emitter(built, found, names, named, always, pointers.Layouts(accesses, known))
    # the jump tables a switch can be written on the index of
    emitter.tables = program.index_tables(entry for entry, f in built.items()
                                          if any(isinstance(block.end, ir.Switch) for block in f.blocks.values()))
    emitter.writes = {entry: set(summary.writes)
                      for entry, summary in list(flow.summaries.items()) + list(flow.outside.items())}
    emitter.recompiled = set(flow.outside)
    emitter.struct_hits = struct_hits
    emitter.float_returns = flow.float_returns
    emitter.icalls = flow.icalls
    variables = {}
    for address, var in sym["vars"].items():
        found = (symbols.STRUCT_TYPE_RE if var.get("struct") else symbols.TYPE_RE).match(var["type"])
        count = found.group(2)
        # an array of a count not given (u32[]) goes on up to the next variable; a variable whose type is a
        # structure is records of it in place
        variables[address] = (var["name"], found.group(1), None if count is None else int(count) if count else -1)
    # the structures, their size and named fields, for the tables of records in place (a field's type a
    # structure's name for a record of it in place, field ... INNER or INNER[N])
    structs = {name: (st.get("size", 0), [(fld["offset"], fld["name"]) + symbols.field_shape(fld)
                                          for fld in sorted(st["fields"], key=lambda f: f["offset"])])
               for name, st in sym["structs"].items()}
    emitter.guest = emit.GuestNames(variables, {address: name for address, name in sym["data"].items()
                                                if address not in sym["vars"]}, structs,
                                    {name: st["base"] for name, st in sym["structs"].items() if st.get("base")})
    # symbols.txt's param and local lines: a parameter by its function and register, a local by the
    # instruction that writes it (wherever that code now is), what a register holds as it starts by the
    # function
    entries_by_name = {name: entry for entry, name in names.items() if entry in built}

    def register_number(text):
        return {name: index for index, name in NAMES.items()}[text]
    emitter.param_names = {(entries_by_name[function], register_number(register)): name
                           for (function, register), name in sym["params"].items() if function in entries_by_name
                           and name != register}     # (a line that gives a structure alone: param F arg2 arg2 S)
    # ... and the parameters of the functions called that stay recompiled (the C runtime's, the XDK's, the
    # ones written by hand, whose NAME_entry is NAME's: callees.py), so that the locals a caller builds an
    # x86_call's arguments in take the callee's names, as the arguments of a decompiled function's call
    # do. Each target of a call (a site of its own for some, flow.aliases) by the function it calls; a
    # call through a pointer (x86_icall) calls no function known.
    import callees     # (here, not at the top: what this file is before pointer_fields is the analysis' key)
    callee_names = callees.parameter_names(sym)
    for target in flow.outside:
        if target in flow.icalls:
            continue
        real = flow.aliases.get(target, target)
        for register, name in callee_names.get(program.functions[real][1], {}).items():
            emitter.param_names.setdefault((target, register_number(register)), name)
    emitter.local_sites ={(where, "r%d" % register_number(register)): name
                           for (function, where, register), name in sym["locals"].items() if where != "entry"}
    emitter.local_names = {(entries_by_name[function], "entry", "r%d" % register_number(register)): name
                           for (function, where, register), name in sym["locals"].items()
                           if where == "entry" and function in entries_by_name}
    emitter.flow = flow
    emitter.comments = dict(sym["comments"])
    for entry, f in built.items():
        structure.split_loop_entries(f, (live_after[entry], fields[entry]))
    texts, problems = {}, collections.Counter()
    examples = {}
    for entry, f in built.items():
        writer = emit.X86Writer(emitter, f, live_after[entry], fields[entry], live_at_start[entry])
        try:
            texts[entry] = writer.write()
        except (core_emit.EmitError, GotoError, ValueError, KeyError, AttributeError, TypeError) as problem:
            key = "%s: %s" % (type(problem).__name__, str(problem).split(":")[-1].strip()[:60])
            problems[key] += 1
            examples.setdefault(key, entry)
    stage("each function written")
    print("  " + ", ".join(stages))
    if for_build and len(texts) < len(built):
        for key, count in problems.most_common(15):
            print("  %5d  %s  e.g. %08X" % (count, key, examples[key]))
        return set(built) - set(texts)
    if for_build:
        texts, entries = for_the_build(program, built, emitter, texts, flow)
        cache = {}
        for entry in texts:
            f = built[entry]
            targets = targets_of(f)
            by_value = emitter.by_value(entry)
            cache["0x%08X" % entry] = {
                "name": emitter.names[entry], "prototype": emitter.prototype(entry), "text": texts[entry],
                "entry_text": entries.get(entry),
                "calls": ["0x%08X" % c for c in sorted(targets & set(built))],
                "recompiled": sorted({emitter.names[c] for c in targets if c in flow.outside and c not in flow.icalls}),
                "registers": [REGISTER_GLOBALS[value[1]] for value in by_value if value[1] in REGISTER_GLOBALS],
                "arguments": sum(1 for value in by_value if ARG0 <= value[1] < ARG0 + ARGUMENTS),
                "by_pointer": len(emitter.by_pointer(entry)), "drops": f.drops or 0}
        with open(DECOMPILED_CACHE, "w") as out:
            json.dump(cache, out)
        # the places the functions called that stay recompiled take their parameters from, as their calls
        # pass them (for tools/check_params.py, through callees.py): each by its symbols.txt name, the
        # registers and stack arguments of all its targets. A call from a function whose stack stays in
        # memory passes nothing as an argument (they are in memory already): such a target says nothing
        # of the places, and a function only those call is not listed
        in_memory = set()
        for f in built.values():
            if getattr(f, "memory_stack", False):
                in_memory |= targets_of(f)
        taken = {}
        for target in flow.outside:
            if target in flow.icalls or target in in_memory:
                continue
            values = emitter.by_value(target)
            known = taken.setdefault(program.functions[flow.aliases.get(target, target)][1],
                                     {"registers": set(), "arguments": 0})
            known["registers"] |= {REGISTER_GLOBALS[value[1]][2:] for value in values if value[1] in REGISTER_GLOBALS}
            known["arguments"] = max(known["arguments"], sum(1 for value in values if ARG0 <= value[1] < ARG0 + ARGUMENTS))
        with open(callees.CALLEE_SIGNATURES, "w") as out:
            json.dump({name: {"registers": sorted(known["registers"]), "arguments": known["arguments"]}
                       for name, known in sorted(taken.items())}, out, indent=1)
        write_build_files(cache, set(cache))
        gotos = sum(text.count("goto ") for text in texts.values())
        print("%d functions written to %s (%d gotos), %d not" % (len(texts), out_dir, gotos, len(built) - len(texts)))
        for key, count in problems.most_common(15):
            print("  %5d  %s  e.g. %08X" % (count, key, examples[key]))
        return
    entries = {}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "decompiled.h"), "w", encoding="ascii", newline="\n") as out:
        out.write(file_header("decompiled.h", "the game's functions the decompiler writes, by their prototypes"))
        out.write("#ifndef DECOMPILED_H\n#define DECOMPILED_H\n\n#include \"decomp.h\"\n#include \"x86.h\"\n\n")
        out.write("\n".join(emitter.prototype(entry) + ";" for entry in texts) + "\n\n#endif\n")
    with open(os.path.join(out_dir, "decompiled.c"), "w", encoding="ascii", errors="replace", newline="\n") as out:
        out.write(file_header("decompiled.c", "the game's functions the decompiler writes so far, and the entries "
                              "the recompiled code calls them by"))
        out.write("#include \"decompiled.h\"\n\n")
        out.write("\n".join(texts[entry] for entry in texts))
        out.write("\n" + "\n".join(entries[entry] for entry in sorted(entries)))
    if for_build:
        with open(DECOMPILED_JSON, "w") as out:
            json.dump({"0x%08X" % entry: emitter.names[entry] + "_entry" for entry in sorted(entries)}, out, indent=1)
        # what tools/verify_c.py --decompiled needs to call each as the original is called
        described = {}
        for entry in sorted(entries):
            by_value = emitter.by_value(entry)
            described["0x%08X" % entry] = {
                "entry": emitter.names[entry] + "_entry",
                "registers": [REGISTER_GLOBALS[value[1]] for value in by_value if value[1] in REGISTER_GLOBALS],
                "arguments": sum(1 for value in by_value if ARG0 <= value[1] < ARG0 + ARGUMENTS),
                "by_pointer": len(emitter.by_pointer(entry)),
                "drops": built[entry].drops or 0}
        with open(DECOMPILED_SIGNATURES, "w") as out:
            json.dump(described, out, indent=1)
    gotos = sum(text.count("goto ") for text in texts.values())
    print("%d functions written to %s (%d gotos), %d not" % (len(texts), out_dir, gotos, len(built) - len(texts)))
    for key, count in problems.most_common(15):
        print("  %5d  %s  e.g. %08X" % (count, key, examples[key]))


def write_build_files(cache, chosen):
    """src/decompiled/ and the lists of the functions in it (analysis/decompiled_functions.json, and
    decompiled_signatures.json for tools/verify_c.py) from the cache tools/decompile.py build keeps:
    the ones of 'chosen' (addresses as the cache writes them) whose calls all reach others chosen."""
    keep = set(chosen) & set(cache)
    changed = True
    while changed:
        changed = False
        for key in sorted(keep):
            if not set(cache[key]["calls"]) <= keep:
                keep.discard(key)
                changed = True
    ordered = sorted(keep, key=lambda key: int(key, 16))
    recompiled_names = sorted({name for key in ordered for name in cache[key].get("recompiled", ())})
    os.makedirs(BUILD_DIR, exist_ok=True)
    with open(os.path.join(BUILD_DIR, "decompiled.h"), "w", encoding="ascii", newline="\n") as out:
        out.write(file_header("decompiled.h", "the game's functions the decompiler writes, by their prototypes, "
                              "and the recompiled ones they call"))
        out.write("#ifndef DECOMPILED_H\n#define DECOMPILED_H\n\n#include \"decomp.h\"\n#include \"x86.h\"\n\n")
        out.write("\n".join(cache[key]["prototype"] + ";" for key in ordered) + "\n\n")
        out.write("/* the functions they call that stay recompiled, as the recompiled code calls them (x86_call) */\n")
        out.write("\n".join("void %s(void);" % name for name in recompiled_names) + "\n\n#endif\n")
    with open(os.path.join(BUILD_DIR, "decompiled.c"), "w", encoding="ascii", errors="replace", newline="\n") as out:
        out.write(file_header("decompiled.c", "the game's functions the decompiler writes so far, and the entries "
                              "the recompiled code calls them by"))
        out.write("#include \"decompiled.h\"\n\n")
        out.write("\n".join(cache[key]["text"] for key in ordered))
        out.write("\n" + "\n".join(cache[key]["entry_text"] for key in ordered))
    with open(DECOMPILED_JSON, "w") as out:
        json.dump({key: cache[key]["name"] + "_entry" for key in ordered}, out, indent=1)
    with open(DECOMPILED_SIGNATURES, "w") as out:
        json.dump({key: {"entry": cache[key]["name"] + "_entry", "registers": cache[key]["registers"],
                         "arguments": cache[key]["arguments"], "by_pointer": cache[key]["by_pointer"],
                         "drops": cache[key]["drops"]} for key in ordered}, out, indent=1)
    return ordered


def subset(low, high):
    """The build's decompiled functions narrowed to those from 'low' up to 'high', from the cache (to
    find the one that changes a scenario's frames, a half at a time)."""
    cache = json.load(open(DECOMPILED_CACHE))
    chosen = {key for key in cache if low <= int(key, 16) < high}
    ordered = write_build_files(cache, chosen)
    print("%d of the %d functions in src/decompiled/, %s up to %s" %
          (len(ordered), len(cache), ordered[0] if ordered else "-", ordered[-1] if ordered else "-"))


def for_the_build(program, built, emitter, texts, flow):
    """The functions that go into the build and their entries: the ones written whose calls all reach
    others that go in or recompiled code, and that the recompiled code calls only if what they take was
    worked out with it (signatures.OPEN: every input a parameter, EAX handed back) and their entry can
    be made."""
    keep = set(texts)
    entries = {}
    # the ones that call recompiled code, themselves or through decompiled functions: their entries
    # keep EBX, EBP, ESI and EDI (entry_text)
    calling = {entry for entry in built if targets_of(built[entry]) & set(flow.outside)}
    changed = True
    while changed:
        changed = False
        for entry in built:
            if entry not in calling and targets_of(built[entry]) & calling:
                calling.add(entry)
                changed = True
    changed = True
    while changed:
        changed = False
        for entry in sorted(keep):
            f = built[entry]
            calls = targets_of(f) - set(flow.outside)
            # every one gets an entry: the recompiler leaves out its body and lists the entry in its
            # dispatch; the recompiled code calls only those of signatures.OPEN
            outside = entry not in signatures.OPEN and any(caller not in keep for caller in program.callers.get(entry, ()))
            text = entry_text(emitter, entry, f.drops or 0, entry in calling)
            if not calls <= keep or outside or text is None:
                keep.discard(entry)
                entries.pop(entry, None)
                changed = True
            elif text is not None:
                entries[entry] = text
    return ({entry: texts[entry] for entry in sorted(keep)},
            {entry: entries[entry] for entry in sorted(keep) if entry in entries})


def main():
    with_jit()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "analyse", "write", "build", "subset"])
    parser.add_argument("out_dir", nargs="?")
    parser.add_argument("high", nargs="?")
    parser.add_argument("--fresh", action="store_true",
                        help="work the analysis out again, whatever the build before left (build, write)")
    parser.add_argument("--only", help="write: only these functions decompiled, by name (NAME,NAME...)")
    parser.add_argument("--whole-stacks", action="store_true",
                        help="a function that hands on the address of a local keeps all its stack in memory, "
                             "as before its guest frame (to compare)")
    args = parser.parse_args()
    global FRESH, ONLY, FRAMES
    FRESH = args.fresh
    FRAMES = not args.whole_stacks
    if args.only:
        if args.command != "write":
            parser.error("--only goes with write")
        ONLY = [name.strip() for name in args.only.split(",") if name.strip()]
    if args.command == "check":
        check()
    elif args.command == "analyse":
        analyse()
    elif args.command == "build":
        write(BUILD_DIR, for_build=True)
    elif args.command == "subset":
        subset(int(args.out_dir, 16), int(args.high, 16))
    else:
        if not args.out_dir:
            parser.error("write needs the folder the C goes to")
        write(args.out_dir)


if __name__ == "__main__":
    main()
