"""
Name:        check_c_structure.py
Description: checks that the ifs, loops, switches and control variables of the decompiled C go where the
             original's jumps go, in every function of the build
Version:     0.1.0
Created:     30-11-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

Decompiles the game again as `decompile.py build` does, into OUT_DIR, and compares two things in each
function: its graph (its blocks and their jumps, as they stand before the structurer touches them) and the
tree the C is written from. The code no scenario reaches is compared too.

    py -3.14 -B tools/check_c_structure.py OUT_DIR             # exits with 1 if anything is wrong, or is left
                                                               # unchecked
    py -3.14 -B tools/check_c_structure.py OUT_DIR --faults 2  # and up to two faults of each kind put into
                                                               # copies of each function's tree, to see them seen
                                                               # (1 too if the runs see one the walk lets by)

Two ways, each with its own code:

- **The walk**: graph and tree side by side, from the start, by every way there is. At each step both have to
  do the same thing: run the same statement, test the same condition (then both go on, each way), switch on
  the same value over the same cases (then each case), or end the same way. Only a test that does nothing
  is passed over, and told: one whose two ways lead to the very same step, which is looked at, and made
  of registers, constants and plain operations alone (IDLE_OPS), so that leaving it out is no loss either.
  There is no list of functions it is for, and nothing else of theirs is passed over.
  The same thing is the graph's own: its very statement, return or value switched on, and in a condition
  its very registers and reads, as the writer names variables and fields by those objects, not by what they
  say (two blocks that say the same, as in StateTransitionAdvance, are still two). Only what is nowhere in
  the graph, a copy split_loop_entries made, has to say the same instead.
  A state is where each of the two is and which control variables are set, and each is looked at once, so
  the walk ends by itself, loops that never end included, and nothing is left to chance: where it ends, no
  outcome of the tests tells graph and tree apart. One cut short by WALK_LIMIT only covers its function in
  part.
- **The runs**, the core's own (tools/core/check_structure.py, its Runner and GraphRunner): 100 runs of both
  on the same made-up outcomes, which have to go through the same blocks and end the same way. Some code no
  run reaches (they go past twenty early returns once in a million), and a run stops after 3,000 blocks: the
  report says how many and where. Four things of the core's check are not used as they are:
  * it compares the tree with the graph as the structurer leaves it, jumps threaded and conditions joined,
    so it would not see a fault in those; here both are compared with the graph from before, and the walk
    with the one from before split_loop_entries too;
  * of a pair where one ended and the other was stopped it compares only what both did before that, so a
    loop that has lost its way out passes; here that is a difference;
  * its outcomes come from hash(), another in each process, and take a comparison of floats and its
    opposite for two conditions; here they come from a digest of the condition, and the two are one;
  * it counts the tests that do nothing, which the tree has not, so the next one of the same condition is
    another one in each; here the runs go without them.

The trees compared have a switch's cases by their labels' addresses; the C has most of them by the index the
original reads its table with, which comes after. So each number written there is looked up apart: word N
of the table, read from the XBE, has to be the address of the case N is written for, and the numbers have
to be all of the table's. And each switch of the tree has to be written, once.

A function counts as checked only if the build has it, its tree was seen once and has no goto left, the
walk came to its end, some run of it ended (or, where no way gets to an end, its runs compared some block),
and none of it found a difference. With an error, or never structured, it is not checked. Every way of
structuring a function that is only tried is walked as well; its gotos may stay, as the C does not take it.

What was checked is the C there is: the functions have to be the ones of analysis/decompiled_functions.json,
and the C written on the way the one in src/decompiled/, byte for byte. The saved analysis is used only
when its key says nothing it was worked out from has changed; else it is worked out again (some 15 minutes)
and kept in OUT_DIR. Nothing of the project's is written: all that a build writes goes to OUT_DIR, any other
write is refused, and the project's own files are hashed before and after.

What it does not see, and what it takes for granted:
- that a condition, a statement or a switch's value is right: they are compared with the graph's. What the
  lift, the data flow or the typing get wrong is in the graph and in the tree alike (the words missing
  from crt_sprintf's calls);
- every outcome of a test is taken as possible, so it may tell a difference the game could never show;
- what comes after the tree, but for those numbers: the C of each statement, condition and index, the ifs,
  loops and braces as they are printed (X86Writer.node), and the steps that work on the text
  (name_controls, forward_results, renumbered). The C's text is compared with the project's, not with the
  tree;
- a value past a switch's table, which the C has no way for (the walk has only the table's cases).
"""
import argparse
import collections
import copy
import hashlib
import importlib.util
import json
import os
import pickle
import shutil
import sys
import time
import types

sys.dont_write_bytecode = True      # (nor does Python write beside what it imports)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import decompile                                        # noqa: E402  (the game's: it finds the core's)
from decompiler import floats, gotos, structure         # noqa: E402
from v60 import ir                                      # noqa: E402

RUNS = 100                  # of each function, the core's number
WALK_LIMIT = 2000000        # states the walk of one function may look at
SPINS = "goes round for ever, doing nothing"    # the one way to stop that is right, where both do it
GOING = 4                   # the steps before a difference the report tells
# the operations a test that does nothing may have: no read of memory, call of a helper, division (which can
# stop the program) or comparison of floats (which leaves the x87's status behind)
IDLE_OPS = frozenset(("add", "sub", "and", "or", "xor", "not", "neg", "shl", "shr", "sar", "zext", "sext", "trunc",
                      "eq", "ne", "lt", "le", "ult", "ule"))

# what decompile.py build writes, by the name it has it under: it goes to OUT_DIR. It reads two of them
# first, so those start as the project's
OUTPUTS = ("DECOMPILED_JSON", "DECOMPILED_SIGNATURES", "DECOMPILED_CACHE", "REFUSED", "PARAM_STRUCTS_REFUSED",
           "PARAM_FLOW", "ANALYSIS_KEPT")
WRITTEN = ("decompiled.c", "decompiled.h")      # into BUILD_DIR


def core_check():
    """The core's check_structure.py. As it loads it asks for the game's game_profile, for a ROOT that only
    its main uses; this game has none, so it gets one with that alone while it loads. It also puts the
    core first in the path, which has a decompile.py of its own: the path is put back."""
    name, path = "game_profile", list(sys.path)
    profile = types.ModuleType(name)
    profile.ROOT = decompile.REPO
    sys.modules[name] = profile
    try:
        place = importlib.util.spec_from_file_location(
            "core_check_structure", os.path.join(decompile.TOOLS, "core", "check_structure.py"))
        module = importlib.util.module_from_spec(place)
        place.loader.exec_module(module)
    finally:
        del sys.modules[name]
        sys.path[:] = path
    return module


core = core_check()


# ---- what is compared ----

def snapshot(function):
    """The graph of 'function' as it stands, whatever is done to it later: the structurer and what comes
    before it change its blocks and where they end, not the statements. 'origin' is the end itself, which a
    tree's End holds; a return is never changed."""
    blocks = {}
    for label, block in function.blocks.items():
        end = copy.copy(block.end)
        if isinstance(end, ir.Switch):
            end.cases = dict(end.cases)
        blocks[label] = types.SimpleNamespace(statements=list(block.statements), end=end, origin=block.end)
    return types.SimpleNamespace(entry=function.entry, blocks=blocks)


def reached(graph):
    """The blocks some way from the start gets to."""
    found, pending = {graph.entry}, [graph.entry]
    while pending:
        end = graph.blocks[pending.pop()].end
        ways = [end.target] if isinstance(end, ir.Goto) else [end.target, end.otherwise] \
            if isinstance(end, ir.Branch) else list(end.cases.values()) if isinstance(end, ir.Switch) else []
        for label in ways:
            if label not in found:
                found.add(label)
                pending.append(label)
    return found


def compared(condition):
    """(the one of a comparison of floats and its opposite that stands for both, whether it is
    'condition')."""
    opposite = floats.complement(condition)
    return (condition, True) if condition.name < opposite.name else (opposite, False)


# ---- the walk ----

class Machine:
    """A graph or a tree as steps, each saying which one comes after it:

        go AFTER                   set NAME VALUE AFTER         control NAME IF_SET IF_CLEAR
        do STATEMENT AFTER WHERE   test KEY IF_TRUE IF_FALSE    switch VALUE {CASE: AFTER}
        end END ORIGIN             stop WHY

    The first three do nothing that shows: 'settle' goes through them, and through the tests that do
    nothing ('idle')."""

    def __init__(self):
        self.steps = []
        self.idle = {}          # a test that does nothing -> the step after it
        self.own = set()        # of a graph, the ids of its statements and ends, and of all its ends read
        self.places = {}        # a label -> the step its code starts at
        self.spins = self.step("stop", SPINS)
        self.off = self.step("stop", "runs off the end")
        self.lost = self.step("stop", "a break or a continue outside any loop")
        self.start = None

    def step(self, *what):
        self.steps.append(what)
        return len(self.steps) - 1

    def place(self, label):
        if label not in self.places:
            self.places[label] = self.step("stop", "jumps to %s, which is nowhere" % shown(label))
        return self.places[label]

    def statements(self, statements, after, where):
        for statement in reversed(statements):
            after = self.step("do", statement, after, where)
        return after

    def test(self, condition, yes, no):
        """The test of 'condition': each comparison of it apart, in C's order, the ones && and || skip
        skipped. A test and its opposite are the same one, its ways exchanged (as the core's Runner.test)."""
        if isinstance(condition, ir.Control):
            return self.step("control", condition.name, yes, no)
        if isinstance(condition, ir.Const):
            return yes if condition.value else no
        key = ("value", condition)
        if floats.is_compare(condition):
            told, holds = compared(condition)
            key = ("value", told)
            if not holds:
                yes, no = no, yes
        elif isinstance(condition, ir.Op):
            name, args = condition.name, condition.args
            if name == "lor":
                return self.test(args[0], yes, self.test(args[1], yes, no))
            if name == "land":
                return self.test(args[0], self.test(args[1], yes, no), no)
            if name in ("eq", "ne") and args[1] == ir.Const(0, 1) and args[0].bits == 1:
                return self.test(args[0], no, yes) if name == "eq" else self.test(args[0], yes, no)
            if name in ("lt", "ult", "eq"):
                key = (name, args[0], args[1])
            elif name == "ne":
                key, yes, no = ("eq", args[0], args[1]), no, yes
            elif name in ("le", "ule"):
                key, yes, no = ({"le": "lt", "ule": "ult"}[name], args[1], args[0]), no, yes
        if gotos.read_names(condition):
            raise ValueError("a control variable inside a comparison")
        return self.step("test", key, yes, no)

    def find_idle(self):
        """Finds the tests that do nothing: whichever way they go, the next step is the same one. The
        original has one whose side was only of flags nobody reads ("cmp eax, -1; jne END; or eax, eax;
        END:", ObjectGetSoundSlotIndex), and no if is written for it."""
        tests = [at for at, what in enumerate(self.steps) if what[0] == "test" and all(
            node.name in IDLE_OPS if isinstance(node, ir.Op) else
            isinstance(node, (ir.Const, ir.Reg, ir.Flag, ir.Temp, ir.Stack))
            for part in what[1][1:] for node in ir.walk(part))]
        more = True
        while more:     # (one may be all there is on a side of another)
            more = False
            for at in tests:
                if at not in self.idle and self.through(self.steps[at][2]) == self.through(self.steps[at][3]):
                    self.idle[at] = self.steps[at][2]
                    more = True

    def through(self, at):
        seen = set()
        while self.steps[at][0] == "go" or at in self.idle:
            if at in seen:
                return self.spins
            seen.add(at)
            at = self.idle[at] if at in self.idle else self.steps[at][1]
        return at

    def settle(self, at, controls):
        """(the next step that shows, the control variables set there) from 'at' with 'controls' set."""
        seen = set()
        while True:
            what = self.steps[at]
            if at in self.idle:
                at = self.idle[at]
            elif what[0] == "go":
                at = what[1]
            elif what[0] == "set":
                controls = controls | {what[1]} if what[2] else controls - {what[1]}
                at = what[3]
            elif what[0] == "control":
                at = what[2] if what[1] in controls else what[3]
            else:
                return at, controls
            if (at, controls) in seen:
                return self.spins, frozenset()
            seen.add((at, controls))


class GraphMachine(Machine):
    def __init__(self, graph):
        super().__init__()
        self.ends = {}          # a block's label -> the step its end starts at
        for label, block in graph.blocks.items():
            end = block.end
            self.own.update(id(statement) for statement in block.statements)
            self.own.add(id(block.origin))
            self.own.update(id(node) for expression in ir.statement_expressions(end) for node in ir.walk(expression))
            if isinstance(end, ir.Goto):
                after = self.place(end.target)
            elif isinstance(end, ir.Branch):
                after = self.test(end.condition, self.place(end.target), self.place(end.otherwise))
            elif isinstance(end, ir.Switch):
                after = self.step("switch", end.address,
                                  {case: self.place(target) for case, target in end.cases.items()})
            else:
                after = self.step("end", end, block.origin)
            self.ends[label] = after
            self.steps[self.place(label)] = ("go", self.statements(block.statements, after, label))
        self.start = self.place(graph.entry)
        self.find_idle()


class TreeMachine(Machine):
    def __init__(self, tree):
        super().__init__()
        self.start = self.nodes(tree, self.off, self.lost, self.lost)
        self.find_idle()

    def nodes(self, nodes, after, leave, again):
        """Where 'nodes' start: 'after', 'leave' and 'again' are where running off their end, break and
        continue go."""
        for node in reversed(nodes):
            after = self.node(node, after, leave, again)
        return after

    def node(self, node, after, leave, again):
        if isinstance(node, structure.Label):
            self.steps[self.place(node.label)] = ("go", after)
            return self.place(node.label)
        if isinstance(node, structure.Code):
            return self.statements(node.statements, after, node.label)
        if isinstance(node, structure.Mark):
            return self.test(node.value, self.step("set", node.name, True, after),
                             self.step("set", node.name, False, after))
        if isinstance(node, structure.End):
            return self.step("end", node.end, node.end)
        if isinstance(node, structure.Goto):
            return self.place(node.label)
        if isinstance(node, structure.Break):
            return leave
        if isinstance(node, structure.Continue):
            return again
        if isinstance(node, structure.If):
            return self.test(node.condition, self.nodes(node.then, after, leave, again),
                             self.nodes(node.otherwise, after, leave, again))
        if isinstance(node, structure.Loop):
            # what comes after a round: its test, or straight the next one
            turn = self.step("stop", "a loop with no test")
            body = self.nodes(node.body, turn, after, turn)
            self.steps[turn] = ("go", self.test(node.condition, body, after) if node.kind in ("while", "do") else body)
            return turn if node.kind == "while" else body
        if isinstance(node, structure.Switch):
            cases, following = {}, after
            for values, body in reversed(node.cases):
                following = self.nodes(body, following, after, again)    # (a case runs on into the next)
                for value in values:
                    if value in cases:
                        raise ValueError("a switch with case %s twice" % shown(value))
                    cases[value] = following
            return self.switch(node.value, cases)
        raise ValueError("a node the check does not know: %r" % (node,))

    def switch(self, value, cases):
        """A switch on 'value': with "x ? CASE : v" (gotos.py's way into one of its cases), CASE while the
        control variable x is set, else where v takes it."""
        if isinstance(value, ir.Op) and value.name == "select" and isinstance(value.args[0], ir.Control):
            control, case, rest = value.args
            return self.step("control", control.name, cases[case.value], self.switch(rest, cases))
        if gotos.read_names(value):
            raise ValueError("a control variable inside a switch's value")
        return self.step("switch", value, cases)


def alike(first, second, own):
    """True if 'second', of the tree, is the expression 'first' of the graph, whose objects' ids are 'own': the
    very same one, or the same operations (gotos.py makes new ones as it takes a control variable out of a
    condition) on the very same registers, reads and so on; a constant, or one that is nowhere in the
    graph, says the same."""
    if first is second:
        return True
    if isinstance(first, ir.Op) and isinstance(second, ir.Op):
        return (first.name, first.bits, len(first.args)) == (second.name, second.bits, len(second.args)) \
            and all(alike(one, two, own) for one, two in zip(first.args, second.args))
    return (isinstance(first, ir.Const) or id(second) not in own) and first == second


def same(first, second, own):
    """None if 'first', a step of the graph, whose objects' ids are 'own', and 'second', one of the tree, do
    the same thing, or else what differs."""
    if first[0] != second[0]:
        return "different steps"
    if first[0] == "do":
        return None if first[1] is second[1] or id(second[1]) not in own and first[1] == second[1] \
            else "different statements"
    if first[0] == "switch":
        return "different values" if not alike(first[1], second[1], own) else \
            "different cases" if set(first[2]) != set(second[2]) else None
    if first[0] == "stop":
        return None if first[1] == second[1] == SPINS else "a stop"
    if first[0] == "end":
        return None if first[2] is second[2] or id(second[2]) not in own and first[1] == second[1] \
            else "different ends"
    return None if first[1][0] == second[1][0] and len(first[1]) == len(second[1]) and all(
        alike(one, two, own) for one, two in zip(first[1][1:], second[1][1:])) else "different tests"


def walk(first, second, limit=WALK_LIMIT):
    """Goes through 'first', a graph's machine, and 'second', a tree's, together by every way: (the states
    looked at, the first difference by the shortest way to one, or None, whether it came to its end)."""
    nothing = frozenset()
    start = (*first.settle(first.start, nothing), *second.settle(second.start, nothing))
    came = {start: None}        # a state -> (the one before it, what both did there)
    pending = collections.deque([start])
    while pending:
        state = pending.popleft()
        one, two = first.steps[state[0]], second.steps[state[2]]
        difference = same(one, two, first.own)
        if difference is not None:
            return len(came), told(came, state, difference, one, two), False
        if one[0] == "do":
            ways = [(one[2], two[2], "")]
        elif one[0] == "test":
            ways = [(one[2], two[2], "true"), (one[3], two[3], "false")]
        elif one[0] == "switch":
            ways = [(one[2][case], two[2][case], "case %s" % shown(case)) for case in one[2]]
        else:
            ways = []
        for after_one, after_two, way in ways:
            following = (*first.settle(after_one, state[1]), *second.settle(after_two, state[3]))
            if following not in came:
                if len(came) >= limit:
                    return len(came), None, False
                came[following] = (state, (one, way))
                pending.append(following)
    return len(came), None, True


def told(came, state, difference, one, two):
    """The text of a difference: its step, the ones that lead to it, and what graph and tree do there."""
    steps = []
    before = came[state]
    while before is not None:
        steps.append(before[1])
        before = came[before[0]]
    last = "; ".join("%s%s" % (said(step), way and " -> " + way) for step, way in reversed(steps[:GOING]))
    return "%s at step %d%s: the graph %s / the tree %s" % (
        difference, len(steps) + 1, " (after %s)" % last if last else "", said(one), said(two))


def shown(value):
    """A label or a case as the C has it: an address in hexadecimal."""
    if isinstance(value, tuple):
        return "(%s)" % " ".join(shown(part) for part in value)
    return "0x%08X" % value if isinstance(value, int) else str(value)


def said(step):
    if step[0] == "do":
        return "does %s in block %s" % (short(step[1]), shown(step[3]))
    if step[0] == "switch":
        return "switches on %s (%d cases)" % (short(step[1]), len(step[2]))
    if step[0] == "stop":
        return step[1]
    return "%ss %s" % (step[0], short(step[1]))


def short(value, most=100):
    text = repr(value)
    return text if len(text) <= most else text[:most] + "..."


# ---- the runs ----

def without_idle(graph):
    """'graph' with a jump in place of each test that does nothing (Machine.find_idle)."""
    machine = GraphMachine(graph)
    return types.SimpleNamespace(entry=graph.entry, blocks={
        label: types.SimpleNamespace(statements=block.statements, origin=block.origin, end=ir.Goto(
            block.end.target) if machine.ends[label] in machine.idle else block.end)
        for label, block in graph.blocks.items()})


class Tests:
    """The core's test of a condition, with a comparison of floats and its opposite as one."""

    def test(self, condition):
        if floats.is_compare(condition):
            told_by, holds = compared(condition)
            return self.outcome(("value", told_by)) == holds
        return super().test(condition)


class GraphRun(Tests, core.GraphRunner):
    pass


class TreeRun(Tests, core.Runner):
    pass


def outcomes_for(run, texts):
    """The made-up outcomes of run number 'run', for both: the n-th test of a condition comes out as a
    digest of the run, n and the condition says, the same in every process ('texts' keeps the conditions'
    texts from one run to the next)."""
    found = {}

    def outcome(key, count):
        value = found.get((key, count))
        if value is None:
            text = texts.get(key)
            if text is None:
                text = texts[key] = repr(key).encode()
                if b" object at 0x" in text:
                    raise ValueError("a condition with no text of its own: %s" % short(key))
            digest = hashlib.blake2b(b"%d %d " % (run, count) + text, digest_size=2).digest()
            value = int.from_bytes(digest, "little")
            if key[0] != "switch":
                value = bool(value & 1)
            found[(key, count)] = value
        return value
    return outcome


def stopped(trace):
    return trace[-1][1] if trace[-1][0] == "stopped" else None


def run_both(graph, tree, runs):
    """'runs' runs of 'graph' and 'tree': (those that ended, the ones cut short by what stopped them, the
    blocks they compared, the first difference or None)."""
    ended, cut, blocks, texts = 0, collections.Counter(), set(), {}
    for run in range(runs):
        outcomes = outcomes_for(run, texts)
        first, second = GraphRun(outcomes).graph(graph), TreeRun(outcomes).run(tree)
        if stopped(first) and stopped(second):
            cut[stopped(first)] += 1
            length = min(len(first), len(second)) - 1
            first, second = first[:length], second[:length]
        elif not stopped(first) and not stopped(second):
            ended += 1
        # (with only one stopped they differ where the other ended: the limit of blocks is the same for both,
        # and on the same outcomes one does not go round 20,000 times for nothing where the other goes on)
        if first != second:
            at = next((index for index, pair in enumerate(zip(first, second)) if pair[0] != pair[1]),
                      min(len(first), len(second)))
            return ended, cut, blocks, "run %d differs at step %d: the graph %s / the tree %s" % (
                run, at + 1, trace_text(first[at:at + 1]), trace_text(second[at:at + 1]))
        blocks.update(step[1] for step in first if step[0] == "block")
    return ended, cut, blocks, None


def trace_text(steps):
    return " ".join(shown(part) for part in steps[0]) if steps else "has ended"


# ---- each function, as the decompiler writes it ----

class Check:
    """What the check says of one function."""

    def __init__(self, name):
        self.name = name
        self.error = None           # why it could not be checked
        self.problems = []
        self.structured = 0         # the times structured() was called for it: once
        self.states = 0             # of the walk
        self.walked = "not made"    # the walk: "whole" if it came to its end, "different" or "cut short"
        self.tried_whole = True     # the walks of the ways only tried came to theirs, or found a difference
        self.idle = []              # the tests of the graph that do nothing, and where they lead, told
        self.ended = 0              # runs
        self.cut = collections.Counter()
        self.blocks = 0             # with statements, that some way gets to
        self.run_blocks = 0         # those, that the runs compared
        self.ends = False           # some way gets to an end
        self.split = False          # split_loop_entries changed its graph
        self.controls = self.switches = self.tried = 0
        self.written = 0            # the switches the writer wrote
        self.indexed = []           # (value, {case: numbers}) of the switches written on their index

    def state(self):
        if self.error is not None or self.structured != 1:
            return "not checked"
        if self.problems:
            return "problems"
        return "in part" if self.part() else "checked"

    def part(self):
        """Why it is covered only in part, '' if it is not."""
        return "the walk: " + self.walked if self.walked != "whole" else \
            "the walk of a way only tried was cut short" if not self.tried_whole else \
            "it can end, and no run of it did" if self.ends and not self.ended else \
            "it cannot end, and its runs compared no block" if not self.ends and not self.run_blocks else ""

    def why(self):
        """What is wrong with it, '' if nothing is."""
        return self.error or ("structured %d times" % self.structured if self.structured != 1 else "") or \
            "; ".join(self.problems) or self.part()

    def line(self):
        return [self.name, self.state(), self.states, self.ended, self.cut["steps"], self.cut["rounds"],
                self.run_blocks, self.blocks, int(self.ends), int(self.split), len(self.idle), self.controls,
                self.switches, self.tried, self.why()]


COLUMNS = ("function", "name", "state", "walk's states", "runs ended", "runs cut (blocks)", "runs cut (rounds)",
           "blocks the runs compared", "blocks", "can end", "graph split", "tests that do nothing",
           "control variables", "switches", "other ways tried", "what is wrong")


class Checker:
    """In the structurer's place while the C is written."""

    def __init__(self, runs, faults=0):
        self.runs, self.faults = runs, faults
        self.split_loop_entries, self.structure, self.structured = \
            structure.split_loop_entries, structure.structure, structure.structured
        self.write_once, self.switch_index = decompile.write_once, decompile.core_emit.switch_index
        self.caught = collections.Counter()     # faults, by (kind, "put", "walk", "runs" or "runs alone")
        self.missed = []                        # the faults the walk lets by
        self.seconds = collections.Counter()
        self.again()

    def again(self):
        """Forgets what it has: what an earlier round said of a function (decompile.write) does not
        count."""
        self.before = {}            # entry -> the graph before split_loop_entries
        self.checks = {}
        self.made = []              # the trees of the function being structured
        self.calls = 0              # of structure()
        self.current = None         # the check of the function being written

    def install(self):
        """Every call of these in the decompiler's looks the name up in the module as it is made
        (decompile.write_once, FunctionWriter.write, structured itself), so it gets these."""
        structure.split_loop_entries = self.splitting
        structure.structure = self.structuring
        structure.structured = self.checking
        decompile.core_emit.switch_index = self.indexing
        decompile.write_once = self.writing

    def writing(self, *arguments):
        self.again()
        return self.write_once(*arguments)

    def splitting(self, function, *arguments, **named):
        self.before.setdefault(function.entry, snapshot(function))
        return self.split_loop_entries(function, *arguments, **named)

    def structuring(self, *arguments, **named):
        self.calls += 1
        found = self.structure(*arguments, **named)
        self.made.append(found[0])
        return found

    def checking(self, function, control_name):
        """structured(): what it hands back is the tree the C is written from, the last it made."""
        check = self.current = self.checks.setdefault(function.entry, Check(function.name))
        check.structured += 1
        graph, self.made = snapshot(function), []
        try:
            found = self.structured(function, control_name)
        except Exception as problem:
            check.error = "the structurer: %s: %s" % (type(problem).__name__, problem)
            raise
        try:
            self.look(function.entry, check, graph, found[0])
        except Exception as problem:    # (the writer takes some of these for its own and leaves the function out)
            check.error = "the check: %s: %s" % (type(problem).__name__, problem)
        return found

    def look(self, entry, check, graph, tree):
        if not self.made or self.made[-1] is not tree:
            raise ValueError("the tree of the C is not the last one made")
        if entry not in self.before:
            raise ValueError("its graph before split_loop_entries was not seen")
        before = self.before[entry]
        nodes = list(gotos.walk(tree))
        check.split = set(before.blocks) != set(graph.blocks)
        check.controls = len({node.name for node in nodes if isinstance(node, structure.Mark)})
        check.switches = sum(isinstance(node, structure.Switch) for node in nodes)
        left = sum(isinstance(node, structure.Goto) for node in nodes)
        if left:
            check.problems.append("%d gotos left" % left)
        clock = time.perf_counter()
        machine = GraphMachine(before)
        reachable = reachable_steps(machine)
        check.ends = any(machine.steps[at][0] == "end" for at in reachable)
        check.idle = ["%s, both ways of which lead to where it %s" % (
            short(machine.steps[at][1]), said(machine.steps[machine.through(at)]))
            for at in sorted(reachable & set(machine.idle))]
        check.states, difference, whole = walk(machine, TreeMachine(tree))
        check.walked = "different" if difference else "whole" if whole else "cut short"
        if difference:
            check.problems.append("the walk: " + difference)
        check.tried = len(self.made) - 1
        for number, other in enumerate(self.made[:-1]):
            _, difference, whole = walk(machine, TreeMachine(other))
            check.tried_whole = check.tried_whole and (whole or difference is not None)
            if difference:
                check.problems.append("way %d only tried: %s" % (number + 1, difference))
        self.seconds["walks"] += time.perf_counter() - clock
        clock = time.perf_counter()
        graph = without_idle(graph)
        check.ended, check.cut, blocks, difference = run_both(graph, tree, self.runs)
        if difference:
            check.problems.append("the runs: " + difference)
        with_code = {label for label in reached(graph) if graph.blocks[label].statements}
        check.blocks, check.run_blocks = len(with_code), len(blocks)
        self.seconds["runs"] += time.perf_counter() - clock
        if self.faults and not check.problems:
            clock = time.perf_counter()
            self.try_faults(entry, check, machine, graph, tree)
            self.seconds["faults"] += time.perf_counter() - clock

    def indexing(self, value, keys, read32):
        """switch_index(), which says the index and the numbers to write a switch on, or None for its
        addresses: the writer asks it about each one as it writes it, after the tree is made."""
        found = self.switch_index(value, keys, read32)
        self.current.written += 1
        if found is not None:
            self.current.indexed.append((value, found[1]))
        return found

    def look_at_switches(self):
        """Compares the switches written with the trees', and the numbers of the ones written on their
        index with the XBE's tables."""
        program = decompile.disassembler.Program()
        tables = program.index_tables([entry for entry, check in self.checks.items() if check.indexed])
        for check in self.checks.values():
            if check.written != check.switches:
                check.problems.append("%d switches in its tree, %d written" % (check.switches, check.written))
            for value, numbers in check.indexed:
                added = value.address.args if isinstance(value, ir.Load) and isinstance(value.address, ir.Op) else ()
                table = next((arg.value for arg in added if isinstance(arg, ir.Const)), None)
                written = sorted((number, case) for case, found in numbers.items() for number in found)
                read = [(number, program.word(table + 4 * number)) for number in range(len(tables.get(table, ())))]
                if written != read or not read:
                    check.problems.append("the switch on the table at %s: written %s, the table %s" % (
                        shown(table), short(written), short(read)))

    def try_faults(self, entry, check, machine, graph, tree):
        """Puts faults into copies of the tree, one at a time: what the walk and the runs say of each."""
        for kind, where, faulty in faulty_trees(tree, self.faults):
            walked = walk(machine, TreeMachine(faulty))[1] is not None
            ran = run_both(graph, faulty, self.runs)[3] is not None
            self.caught.update({(kind, "put"): 1, (kind, "walk"): walked, (kind, "runs"): ran,
                                (kind, "runs alone"): ran and not walked})
            if not walked:
                self.missed.append((kind, entry, check.name, where))


def reachable_steps(machine):
    """The steps some way from the machine's start gets to."""
    found, pending = {machine.start}, [machine.start]
    while pending:
        what = machine.steps[pending.pop()]
        after = {"go": what[1:2], "set": what[3:4], "control": what[2:4], "do": what[2:3], "test": what[2:4]}.get(
            what[0], tuple(what[2].values()) if what[0] == "switch" else ())
        for at in after:
            if at not in found:
                found.add(at)
                pending.append(at)
    return found


# ---- faults, to see that they are seen ----

def copied(nodes):
    """A copy of a tree whose nodes can be changed: the statements, conditions and ends are the same ones."""
    found = []
    for node in nodes:
        node = copy.copy(node)
        if isinstance(node, structure.If):
            node.then, node.otherwise = copied(node.then), copied(node.otherwise)
        elif isinstance(node, structure.Loop):
            node.body = copied(node.body)
        elif isinstance(node, structure.Switch):
            node.cases = [(list(values), copied(body)) for values, body in node.cases]
        found.append(node)
    return found


def places(nodes):
    """(the list, the position in it) of every node."""
    for index, node in enumerate(nodes):
        yield nodes, index
        for inner in gotos.children(node):
            yield from places(inner)


def exchange_sides(nodes, index):
    nodes[index].then, nodes[index].otherwise = nodes[index].otherwise, nodes[index].then


def lose_else(nodes, index):
    """What the else had runs whichever way the test goes."""
    nodes[index + 1:index + 1], nodes[index].otherwise = nodes[index].otherwise, []


def lose(nodes, index):
    del nodes[index]


def turn_condition(nodes, index):
    nodes[index].condition = structure.negate(nodes[index].condition)


def test_elsewhere(nodes, index):
    """A loop's test at its other end."""
    nodes[index].kind = "do" if nodes[index].kind == "while" else "while"


def wrong_case(nodes, index):
    """The first case's value among the second one's."""
    cases = nodes[index].cases
    cases[1][0].append(cases[0][0].pop())


def join_wrong(nodes, index):
    condition = nodes[index].condition
    nodes[index].condition = ir.op("land" if condition.name == "lor" else "lor", condition.args, 1)


def set_wrong(nodes, index):
    nodes[index].value = gotos.negate_condition(nodes[index].value)


def later(nodes, index):
    """A control variable set after the node that comes next, not before it."""
    nodes[index], nodes[index + 1] = nodes[index + 1], nodes[index]


def is_if(nodes, index):
    return isinstance(nodes[index], structure.If)


def has_else(nodes, index):
    return is_if(nodes, index) and bool(nodes[index].otherwise)


def joined(nodes, index):
    return is_if(nodes, index) and getattr(nodes[index].condition, "name", "") in ("lor", "land")


def reads_control(nodes, index):
    return is_if(nodes, index) and bool(gotos.read_names(nodes[index].condition))


def has_test(nodes, index):
    return isinstance(nodes[index], structure.Loop) and nodes[index].condition is not None


def has_cases(nodes, index):
    return isinstance(nodes[index], structure.Switch) and len(nodes[index].cases) > 1


def has_code(nodes, index):
    return isinstance(nodes[index], structure.Code) and bool(nodes[index].statements)


def before_another(nodes, index):
    return isinstance(nodes[index], structure.Mark) and index + 1 < len(nodes)


def a(kind):
    return lambda nodes, index: isinstance(nodes[index], kind)


FAULTS = (      # (the fault, the nodes it can be put in, what puts it there)
    ("an if's sides exchanged", is_if, exchange_sides),
    ("an else lost (its code always runs)", has_else, lose_else),
    ("&& for ||, or || for &&", joined, join_wrong),
    ("a break lost", a(structure.Break), lose),
    ("a continue lost", a(structure.Continue), lose),
    ("a return lost", a(structure.End), lose),
    ("a block's code lost", has_code, lose),
    ("a loop's condition turned round", has_test, turn_condition),
    ("a loop's test at its other end", has_test, test_elsewhere),
    ("a switch's case in another body", has_cases, wrong_case),
    ("a control variable set wrong", a(structure.Mark), set_wrong),
    ("a control variable not set", a(structure.Mark), lose),
    ("a control variable set too late", before_another, later),
    ("a control variable read wrong", reads_control, turn_condition),
)


def faulty_trees(tree, most):
    """(the fault, the number of the node it is in, a copy of 'tree' with it), for up to 'most' nodes a
    fault, spread over the tree."""
    everywhere = list(places(tree))
    for kind, fits, fault in FAULTS:
        found = [number for number, (nodes, index) in enumerate(everywhere) if fits(nodes, index)]
        for number in found[::-(-len(found) // most) or 1][:most]:
            faulty = copied(tree)
            fault(*list(places(faulty))[number])
            yield kind, number, faulty


# ---- what is written, and where ----

def digest(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def own_file(path, out_dir):
    return os.path.join(out_dir, os.path.basename(path))


def redirect(out_dir):
    """Sends what a build writes to 'out_dir'; the project's own files, {what decompile.py calls each: its
    path}."""
    import callees
    project = {name: getattr(decompile, name) for name in OUTPUTS}
    project["CALLEE_SIGNATURES"] = callees.CALLEE_SIGNATURES
    project.update({name: os.path.join(decompile.BUILD_DIR, name) for name in WRITTEN})
    for name in OUTPUTS:
        setattr(decompile, name, own_file(project[name], out_dir))
    callees.CALLEE_SIGNATURES = own_file(project["CALLEE_SIGNATURES"], out_dir)
    decompile.BUILD_DIR = os.path.join(out_dir, "decompiled")
    for name in ("REFUSED", "CALLEE_SIGNATURES"):
        if os.path.exists(project[name]):
            shutil.copyfile(project[name], own_file(project[name], out_dir))
        elif os.path.exists(own_file(project[name], out_dir)):
            os.remove(own_file(project[name], out_dir))     # (of an earlier check)
    return project


def choose_analysis(project):
    """Puts in OUT_DIR the analysis the check can use: one whose key is the sources' as they are now, left
    there by an earlier check or the last build's; what it says of it. With none kept_analysis, which
    asks for the key again, works it out and keeps it there."""
    refused = frozenset()
    if os.path.exists(decompile.REFUSED):
        with open(decompile.REFUSED) as file:
            refused = frozenset(int(address, 16) for address in json.load(file))
    key = decompile.analysis_key(True, refused)
    for path, whose in ((decompile.ANALYSIS_KEPT, "an earlier check's"),
                        (project["ANALYSIS_KEPT"], "the last build's")):
        if os.path.exists(path):
            with open(path, "rb") as kept:
                if pickle.load(kept) == key:    # (the project's own files: never one from elsewhere)
                    if path != decompile.ANALYSIS_KEPT:
                        shutil.copyfile(path, decompile.ANALYSIS_KEPT)
                    return "%s, of these sources" % whose, key
    return "none is of these sources: worked out again", key


def only_write_in(folder):
    """Refuses for the rest of this process any file opened to be written, made, moved or removed out of
    'folder'."""
    folder = os.path.normcase(os.path.realpath(folder)) + os.sep

    def allowed(path):
        if not isinstance(path, (str, bytes, os.PathLike)):
            return True     # (a file already open, by its number)
        path = os.fsdecode(path)
        return (os.path.normcase(os.path.realpath(path)) + os.sep).startswith(folder) or \
            os.path.basename(path).lower() == os.devnull

    def look(event, arguments):
        paths = ()
        if event == "open":
            path, mode, flags = arguments
            if isinstance(mode, str) and set(mode) & set("wax+") or \
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
                paths = (path,)
        elif event in ("os.rename", "os.link", "os.symlink"):
            paths = arguments[:2]
        elif event in ("os.remove", "os.mkdir", "os.rmdir", "os.truncate", "os.utime", "shutil.rmtree"):
            paths = arguments[:1]
        elif event in ("subprocess.Popen", "os.system"):
            raise PermissionError("check_c_structure.py starts nothing else")
        for path in paths:
            if not allowed(path):
                raise PermissionError("check_c_structure.py writes nothing outside %s: %s (%s)" % (folder, path, event))
    sys.addaudithook(look)


# ---- the report ----

def shown_name(expected, address):
    """'expected' has each function by its entry's name."""
    return expected[address][:-len("_entry")]


def report(checker, expected, project, out_dir, hashes):
    """Prints what was found; True if all of it is as it should be."""
    checks = checker.checks
    with open(decompile.DECOMPILED_JSON) as file:
        shipped = json.load(file)
    good = True

    # the functions
    print("\nThe functions")
    print("  expected (analysis/decompiled_functions.json): %d; this build has %d" % (len(expected), len(shipped)))
    for address in sorted(set(expected) ^ set(shipped)):
        good = False
        print("  %s %s is only in %s" % (address, expected.get(address) or shipped[address],
                                         "the list" if address in expected else "this build"))
    renamed = [address for address in set(expected) & set(shipped) if expected[address] != shipped[address]]
    if renamed:
        good = False
        print("  %d with another name, e.g. %s" % (len(renamed), min(renamed)))
    with open(decompile.REFUSED) as file:
        refused = json.load(file)
    others = sorted(set(checks) - {int(address, 16) for address in expected})
    print("  the analysis has %d; structured %d: those, and %d written and left out by for_the_build%s" % (
        len(checker.before), len(checks), len(others),
        " (%s)" % ", ".join("%08X %s" % (entry, checks[entry].state()) for entry in others[:20]) if others else ""))
    print("  the C writer refuses %d, left recompiled, out of the analysis: %s" % (
        len(refused), ", ".join(refused) or "-"))

    # what each came out as
    missing = Check("")
    missing.error = "never structured"
    found = {address: checks.get(int(address, 16), missing) for address in sorted(expected, key=lambda a: int(a, 16))}
    states = collections.Counter(check.state() for check in found.values())
    listed = os.path.join(out_dir, "functions.tsv")
    with open(listed, "w", encoding="utf-8", newline="\n") as out:
        out.write("\t".join(COLUMNS) + "\n")
        for address, check in found.items():
            line = check.line()
            out.write("\t".join(str(part) for part in [address, shown_name(expected, address)] + line[1:]) + "\n")
    all_of = list(found.values())
    print("\nThe check")
    print("  expected %d: checked %d, covered only in part %d, not checked %d, with problems %d" % (
        len(expected), states["checked"], states["in part"], states["not checked"], states["problems"]))
    walks = collections.Counter(check.walked for check in all_of)
    print("  the walk: %d functions to the end of every way, %d with a difference, %d cut short, %d not made; %d "
          "states, %d the largest" % (walks["whole"], walks["different"], walks["cut short"], walks["not made"],
                                      sum(check.states for check in all_of),
                                      max((check.states for check in all_of), default=0)))
    idle = [(address, one) for address, check in found.items() for one in check.idle]
    print("  tests that do nothing, passed over: %d in %d functions" % (
        len(idle), len({address for address, _ in idle})))
    for address, one in idle:
        print("    %s %s: %s" % (address, shown_name(expected, address), one))
    print("  structure() was called %d times: %d for the tree of the C, %d for a way only tried (walked too)" % (
        checker.calls, sum(check.structured for check in checks.values()),
        sum(check.tried for check in checks.values())))
    print("  of the functions, %d whose graph split_loop_entries changed, %d with control variables (%d), %d with "
          "switches (%d)" % (sum(check.split for check in all_of), sum(check.controls > 0 for check in all_of),
                             sum(check.controls for check in all_of), sum(check.switches > 0 for check in all_of),
                             sum(check.switches for check in all_of)))
    indexed = [numbers for check in all_of for _, numbers in check.indexed]
    print("  the switches written: %d, of them %d on their index (%d numbers, looked up in the XBE's tables)" % (
        sum(check.written for check in all_of), len(indexed),
        sum(len(found) for numbers in indexed for found in numbers.values())))
    ended, cut = sum(check.ended for check in all_of), sum((check.cut for check in all_of), collections.Counter())
    never = [check for check in all_of if not check.ended]
    short_of = [check for check in all_of if check.run_blocks < check.blocks]
    print("  the runs, %d a function: %d ended, %d cut short (%s)" % (
        checker.runs, ended, sum(cut.values()),
        ", ".join("%d by the limit of %s" % (number, what) for what, number in sorted(cut.items())) or "none"))
    print("  the runs alone: %d functions had none that ended (%d of them have no way to an end), and in %d some "
          "block was in none (%d of %d blocks); those the walk covers" % (
              len(never), sum(not check.ends for check in never), len(short_of),
              sum(check.blocks - check.run_blocks for check in all_of), sum(check.blocks for check in all_of)))
    for check in never[:20]:
        print("    none ended: %s%s" % (check.name, "" if check.ends else ", which has no way to an end"))
    for address, check in found.items():
        if check.state() != "checked":
            print("  %s: %s %s: %s" % (check.state(), address, shown_name(expected, address), check.why()))
    for entry in others:
        if checks[entry].state() != "checked":
            print("  not in the build, %s: %08X %s: %s" % (checks[entry].state(), entry, checks[entry].name,
                                                           checks[entry].why()))
    good = good and states["checked"] == len(expected) and len(expected) > 0

    if checker.faults:
        print("\nThe faults put in (up to %d of each kind in each function, one at a time)" % checker.faults)
        columns = ("put", "walk", "runs", "runs alone")
        print("  %-38s %8s %8s %8s %12s" % (("", "put", "walk", "runs", "runs alone")))
        for kind, _, _ in FAULTS:
            print("  %-38s %8d %8d %8d %12d" % ((kind,) + tuple(checker.caught[kind, what] for what in columns)))
        alone = sum(checker.caught[kind, "runs alone"] for kind, _, _ in FAULTS)
        print("  in all: %s; the walk lets by %d (faults_missed.tsv)%s" % (
            ", ".join("%s %d" % (what, sum(checker.caught[kind, what] for kind, _, _ in FAULTS)) for what in columns),
            len(checker.missed), "" if not alone else ", and some the runs see: THERE IS A HOLE IN IT"))
        good = good and not alone
        with open(os.path.join(out_dir, "faults_missed.tsv"), "w", encoding="utf-8", newline="\n") as out:
            for kind, entry, name, where in checker.missed:
                out.write("%s\t0x%08X\t%s\t%d\n" % (kind, entry, name, where))

    # that it was the C there is, and that nothing else was touched
    print("\nThe project's files")
    for name in WRITTEN:
        alike = digest(os.path.join(decompile.BUILD_DIR, name)) == hashes[project[name]]
        good = good and alike
        print("  %s as written here: %s" % (os.path.relpath(project[name], decompile.REPO),
                                            "the same, byte for byte" if alike else "NOT THE SAME"))
    changed = [path for path in hashes if digest(path) != hashes[path]]
    good = good and not changed
    print("  the %d a build writes, hashed before and after: %s" % (
        len(hashes), "none changed" if not changed else "CHANGED: " + ", ".join(
            os.path.relpath(path, decompile.REPO) for path in changed)))
    print("  %s: %s" % (os.path.relpath(listed, decompile.REPO), digest(listed)))
    return good


def main():
    decompile.with_jit()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out_dir", help="where all that is written goes (not one of the project's folders)")
    parser.add_argument("--runs", type=int, default=RUNS, help="runs of each function (%d)" % RUNS)
    parser.add_argument("--faults", type=int, default=0, metavar="N",
                        help="put up to N faults of each kind in copies of each function's tree, to see them seen")
    args = parser.parse_args()
    if args.runs < 1 or args.faults < 0:
        parser.error("--runs has to be 1 or more, and --faults 0 or more")
    out_dir = os.path.realpath(args.out_dir)
    if any(os.path.normcase(os.path.realpath(os.path.join(decompile.REPO, name))) in
           (os.path.normcase(out_dir), os.path.normcase(os.path.dirname(out_dir)))
           for name in ("", "analysis", "src", "tools", "symbols", "game")):
        parser.error("OUT_DIR cannot be the repository, nor in analysis, src, tools, symbols or game")
    started = time.time()
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    os.makedirs(os.path.join(out_dir, "decompiled"), exist_ok=True)
    with open(decompile.DECOMPILED_JSON) as file:
        expected = json.load(file)
    project = redirect(out_dir)
    hashes = {path: digest(path) for path in project.values()}
    only_write_in(out_dir)
    whose, key = choose_analysis(project)
    print("the saved analysis: %s (%s)" % (whose, key[:16]), flush=True)
    checker = Checker(args.runs, args.faults)
    checker.install()
    decompile.write(decompile.BUILD_DIR, for_build=True)
    checker.look_at_switches()
    good = report(checker, expected, project, out_dir, hashes)
    print("\n%s (%.0f s in all; %s)" % (
        "Every function checked, with no problem" if good else "NOT every function checked with no problem",
        time.time() - started, ", ".join("%s %.0f s" % item for item in checker.seconds.items())))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
