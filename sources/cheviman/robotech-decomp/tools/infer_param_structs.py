"""Proposes the structure a parameter points at from its callers and its callees, with the evidence.

    py -3.14 tools/infer_param_structs.py ROUND [OUT_DIR]

symbols.txt types parameters by their structure (`param FUNCTION REG NAME STRUCT`); the decompiler's typing
follows one only inside its own function. This reads what the last build left (analysis/param_flow.json,
written by tools/decompile.py's param_flow: every argument a call hands a callee as the caller's typing
knows it, and the offsets each function reads and writes through each parameter symbols.txt gives no
structure) and proposes STRUCT for such a parameter:

- caller to callee: every call site that hands the parameter a typed value (a typed parameter or a copy of
  it, a pointer read from a field that points at a structure, an embedded record's address, the address
  of a variable of a structure) hands the same STRUCT, or structures one of which is the others' base
  (that base is proposed: the family's shared record);
- callee to caller: the parameter is handed on unchanged (or copied) to callees' parameters typed STRUCT,
  or structures on one line of bases (the most derived is proposed: it is all of them);
- both, when they agree (one structure is the other's base: the more derived one);

and only when
- no call site hands it a value typed otherwise: a small number, a constant other than 0, a place inside
  a structure that is no record of its own, another structure;
- it is no handle: handed to GameObjectFromHandle or ObjectHandleIsAlive, to a callee's parameter named
  handle, or compared with GameObjectLastHandle;
- it is no message's data (a parameter `data` or `message_data` of a function that takes a `message`: a
  state machine's, whose data is a start record on one message and a shot on another);
- its own function reads it (or writes through it) only inside STRUCT's size, and at least one of those
  reads is at a field STRUCT (or its base, or a record in place in it) names.

Writes OUT_DIR/inferred_ROUND.txt, the proposal (`param FUNCTION REG NAME STRUCT  # inferred: ...`, NAME the
parameter's name in symbols.txt, or its register's while it has none), and OUT_DIR/refused_ROUND.txt, the
parameters with evidence that were not proposed, with the reason, and OUT_DIR/suspects_ROUND.txt, the
parameters symbols.txt already types by a structure that look like handles (one compared with
GameObjectLastHandle; a caller that hands a typed value to a handle's place), for a lane to look at.
OUT_DIR is build/sessions13 by default.
Changes nothing else: the proposal goes into symbols.txt with tools/apply_proposal.py.

The rounds need no build between them: a parameter symbols.txt types (an earlier round's line, applied)
that the build's typing gave none is taken as known, at the call sites that hand it on unchanged, copied
or moved by a constant, as the next build's typing would follow it. What it does not follow without a
build: a value read through such a parameter from a field that points at a structure
(Entity_spec(entity)), and a parameter's reads once it is typed (they are the same offsets).
"""
import bisect
import collections
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import symbols as S

PARAM_FLOW = os.path.join(REPO, "analysis", "param_flow.json")
HANDLE_FUNCTIONS = {"GameObjectFromHandle", "ObjectHandleIsAlive"}


class Structs:
    """symbols.txt's structures: their bases, sizes and named places."""

    def __init__(self, sym):
        self.structs = sym["structs"]
        self.vars = sorted(sym["vars"].items(), key=lambda item: item[0])
        self.starts = [address for address, _ in self.vars]

    def size(self, name):
        return self.structs.get(name, {}).get("size", 0)

    def lineage(self, name):
        out = []
        while name in self.structs and name not in out:
            out.append(name)
            name = self.structs[name].get("base")
        return out

    def spans(self, name):
        """(offset, end, field) of every field of 'name' and its bases, the own ones first."""
        out = []
        for owner in self.lineage(name):
            fields = sorted(self.structs[owner]["fields"], key=lambda f: f["offset"])
            for i, field in enumerate(fields):
                size = S.field_size(field, self.structs)
                if size == 0:     # TYPE[]: up to the next field, or the structure's end
                    size = (fields[i + 1]["offset"] if i + 1 < len(fields) else self.size(owner)) - field["offset"]
                out.append((field["offset"], field["offset"] + max(size, 1), field))
        return out

    def field_at(self, name, offset, depth=0):
        """The field (a dotted path through records in place) 'offset' of a 'name' falls in, or None."""
        for start, end, field in self.spans(name):
            if start <= offset < end:
                if field.get("embed") and depth < 8:
                    kind, _ = S.field_shape(field)
                    one = self.size(kind)
                    inner = self.field_at(kind, (offset - start) % one, depth + 1) if one else None
                    return None if inner is None else field["name"] + "." + inner
                return field["name"]
        return None

    def record_at(self, name, offset, depth=0):
        """The structure whose record starts 'offset' bytes into a 'name' (itself at 0, a record in place in
        it), or None for a place inside one that is no record's start."""
        if offset == 0:
            return name
        for start, end, field in self.spans(name):
            if start <= offset < end and field.get("embed") and depth < 8:
                kind, _ = S.field_shape(field)
                one = self.size(kind)
                if one:
                    return self.record_at(kind, (offset - start) % one, depth + 1)
        return None

    def variable_at(self, address):
        """(the variable, offset into it) of a constant address, or None."""
        at = bisect.bisect_right(self.starts, address) - 1
        for start, var in self.vars[max(at, 0):at + 1]:
            if var.get("struct"):
                found = S.STRUCT_TYPE_RE.match(var["type"])
                count = found.group(2)
                size = self.size(var["struct"]) * (int(count) if count else 1 if count is None else 1)
            else:
                kind, count = S.TYPE_RE.match(var["type"]).groups()
                size = S.WIDTHS[kind] * (int(count) if count else 1)
            if start <= address < start + max(size, 1):
                return var, address - start
        return None

    def base_of_all(self, names):
        """The one of 'names' every other extends (their shared record), or None."""
        for name in names:
            if all(name in self.lineage(other) for other in names):
                return name
        return None

    def derived_of_all(self, names):
        """The one of 'names' that extends every other, or None."""
        for name in names:
            if all(other in self.lineage(name) for other in names):
                return name
        return None


def what_is(site, structs, known=None):
    """What a call site hands: ("struct", NAME), ("param", FUNCTION, REG) a parameter of the caller's own
    unchanged, ("null",), ("untyped",) (a parameter of the caller's own moved: nothing known), or
    ("other", why). A parameter of the caller's that 'known' ({(function, register): struct}) types,
    and the build's typing did not yet (an earlier round's line), is that structure, as far into it as
    the site has it moved: the typing would have followed it so through copies and constants."""
    kind, offset = site["kind"], site["offset"]
    if kind[0] == "param" and known and (kind[1], kind[2]) in known:
        kind = [known[(kind[1], kind[2])]]
    if kind[0] == "param":
        return ("param", kind[1], kind[2]) if offset == 0 else ("untyped",)
    if kind[0] in structs.structs:
        record = structs.record_at(kind[0], offset)
        if record is not None:
            return ("struct", record)
        return ("other", "a place inside a %s (+0x%X)" % (kind[0], offset))
    if kind[0] == "const":
        if offset == 0:
            return ("null",)
        found = structs.variable_at(offset)
        if found is not None and found[0].get("struct"):
            record = structs.record_at(found[0]["struct"], found[1] % max(structs.size(found[0]["struct"]), 1))
            if record is not None:
                return ("struct", record)
            return ("other", "a place inside %s (+0x%X)" % (found[0]["name"], found[1]))
        if found is not None:
            return ("other", "the address of %s%s" % (found[0]["name"], " + 0x%X" % found[1] if found[1] else ""))
        return ("other", "the constant 0x%X" % offset)
    if kind[0] == "offset":
        return ("other", "a small number")
    return ("other", kind[0])


def listed(names, most=4):
    names = sorted(names)
    return ", ".join(names[:most]) + (", +%d more" % (len(names) - most) if len(names) > most else "")


def infer(sym, flow):
    structs = Structs(sym)
    # a parameter symbols.txt types now that the build's typing did not (an earlier round's line, applied
    # since the build): known, as the next build would know it
    known = {key: struct for key, struct in sym["param_structs"].items()}
    params = {}
    for p in flow["params"]:
        key = (p["function"], p["register"])
        if p["struct"] is None and key in known:
            p = dict(p, struct=known[key], assumed=True)
        params[key] = p
    into = collections.defaultdict(list)        # (callee, place) -> [(caller, what)]
    out_of = collections.defaultdict(list)      # (caller, register) -> [(callee, place)], handed on unchanged
    for site in flow["sites"]:
        what = what_is(site, structs, known)
        if site["decompiled"]:
            into[(site["callee"], site["place"])].append((site["caller"], what))
        if what[0] == "param" and what[1] == site["caller"]:
            out_of[(site["caller"], what[2])].append((site["callee"], site["place"]))
    # the parameters symbols.txt types that look like handles: one compared with GameObjectLastHandle, a
    # typed value handed to a handle's place
    suspects = []
    for key in sorted(params):
        if params[key]["struct"] is not None and params[key]["compared_with_last_handle"]:
            suspects.append("param  %s  %s  %s  %s  # a %s compared with GameObjectLastHandle in it: a handle?" % (
                key[0], key[1], sym["params"].get(key, key[1]), params[key]["struct"], params[key]["struct"]))
    handed = collections.defaultdict(set)
    for site in flow["sites"]:
        what = what_is(site, structs, known)
        if what[0] == "struct" and site["offset"] == 0 and (site["callee"] in HANDLE_FUNCTIONS or
                                                             sym["params"].get((site["callee"], site["place"])) == "handle"):
            handed[(site["caller"], what[1])].add("%s %s" % (site["callee"], site["place"]))
    for (caller, struct), places in sorted(handed.items()):
        typed = [key for key in params if key[0] == caller and params[key]["struct"] == struct]
        suspects.append("# %s hands a %s to %s%s" % (caller, struct, listed(places),
                                                     " (its %s is typed %s)" % (", ".join(k[1] for k in typed), struct)
                                                     if typed else ""))
    names_of = collections.defaultdict(set)
    for (function, _), name in sym["params"].items():
        names_of[function].add(name)
    proposed, refused = [], []
    for key in sorted(params):
        p = params[key]
        if p["struct"] is not None:
            continue
        function, register = key
        name = sym["params"].get(key, register)
        handed = into.get(key, [])
        from_callers = collections.Counter(what[1] for _, what in handed if what[0] == "struct")
        callers_of = collections.defaultdict(set)
        for caller, what in handed:
            if what[0] == "struct":
                callers_of[what[1]].add(caller)
        others = collections.defaultdict(set)
        for caller, what in handed:
            if what[0] == "other":
                others[what[1]].add(caller)
        handles, from_callees = set(), collections.defaultdict(set)
        for callee, place in out_of.get(key, []):
            if callee in HANDLE_FUNCTIONS or sym["params"].get((callee, place)) == "handle":
                handles.add("%s's %s" % (callee, place))
            struct = sym["param_structs"].get((callee, place))
            if struct is not None:
                from_callees[struct].add(callee)
        if p["compared_with_last_handle"]:
            handles.add("compared with GameObjectLastHandle")
        if not from_callers and not from_callees:
            continue
        evidence = []
        if from_callers:
            evidence.append("%d call sites (%s)" % (sum(from_callers.values()),
                                                    listed({c for s in callers_of.values() for c in s})))
        if from_callees:
            evidence.append("handed on to %s" % listed("%s %s" % (callee, struct) for struct, cs in from_callees.items()
                                                       for callee in cs))
        line = "param  %s  %s  %s" % (function, register, name)

        def refuse(why, struct=None):
            refused.append("%s%s  # refused: %s; %s" % (line, "  " + struct if struct else "", why, "; ".join(evidence)))

        if handles:
            refuse("a handle (%s)" % listed(handles))
            continue
        if name in ("data", "message_data") and names_of[function] & {"message", "game_message"}:
            # (a state machine's data: what it points at is the message's, a start record on one, a shot on
            # another; which reads go with which message the flow does not say)
            refuse("a message's data (its function takes a message)")
            continue
        if others:
            refuse("call sites hand it something else: %s" % "; ".join(
                "%s (%s)" % (what, listed(callers)) for what, callers in sorted(others.items())))
            continue
        chosen = []
        if from_callers:
            base = structs.base_of_all(list(from_callers))
            if base is None:
                refuse("its callers disagree: %s" % ", ".join("%s (%s)" % (s, listed(callers_of[s]))
                                                              for s in sorted(from_callers)))
                continue
            chosen.append(base)
        if from_callees:
            derived = structs.derived_of_all(list(from_callees))
            if derived is None:
                refuse("its callees disagree: %s" % ", ".join("%s (%s)" % (s, listed(c)) for s, c in sorted(from_callees.items())))
                continue
            chosen.append(derived)
        struct = structs.derived_of_all(chosen)
        if struct is None:
            refuse("its callers (%s) and its callees (%s) disagree" % tuple(chosen))
            continue
        reads = p["reads"]
        total = sum(count for _, _, count in reads)
        size = structs.size(struct)
        past = sorted({offset for offset, bits, _ in reads if offset + max(bits // 8, 1) > size})
        if past:
            refuse("reads past its 0x%X bytes: %s" % (size, ", ".join("+0x%X" % o for o in past[:6])
                                                      + (" ..." if len(past) > 6 else "")), struct)
            continue
        named = sum(count for offset, _, count in reads if structs.field_at(struct, offset) is not None)
        if total == 0:
            refuse("no reads of its own", struct)
            continue
        if named == 0:
            refuse("none of its %d reads at a field %s names" % (total, struct), struct)
            continue
        proposed.append((function, register, name, struct, "%s, %d of %d reads named" % ("; ".join(evidence), named, total)))
    return proposed, refused, suspects


def main():
    if len(sys.argv) < 2 or not sys.argv[1].isdigit():
        sys.exit(__doc__)
    round_ = int(sys.argv[1])
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(REPO, "build", "sessions13")
    sym = S.load()
    flow = json.load(open(PARAM_FLOW))
    proposed, refused, suspects = infer(sym, flow)
    with open(os.path.join(out_dir, "inferred_%d.txt" % round_), "w", encoding="utf-8", newline="\n") as out:
        out.write("# round %d: the parameters' structures from their callers and callees (tools/infer_param_structs.py)\n"
                  % round_)
        for function, register, name, struct, why in proposed:
            out.write("param  %s  %s  %s  %s  # inferred: %s\n" % (function, register, name, struct, why))
    with open(os.path.join(out_dir, "refused_%d.txt" % round_), "w", encoding="utf-8", newline="\n") as out:
        out.write("# round %d: parameters with evidence, not proposed, and why\n" % round_)
        out.write("".join(line + "\n" for line in refused))
    with open(os.path.join(out_dir, "suspects_%d.txt" % round_), "w", encoding="utf-8", newline="\n") as out:
        out.write("# round %d: parameters symbols.txt types by a structure that look like handles (not changed)\n"
                  % round_)
        out.write("".join(line + "\n" for line in suspects))
    reasons = collections.Counter(line.split("# refused: ")[1].split(":")[0].split(" (")[0].split(";")[0]
                                  for line in refused)
    untyped = sum(1 for p in flow["params"] if p["struct"] is None and (p["function"], p["register"])
                  not in sym["param_structs"])
    print("round %d: %d parameters without a structure; %d proposed (%s), %d refused" % (
        round_, untyped, len(proposed), ", ".join("%s %d" % item for item in collections.Counter(
            p[3] for p in proposed).most_common(6)), len(refused)))
    print("  %d typed parameters compared with GameObjectLastHandle, %d callers handing a typed value as a handle "
          "(suspects_%d.txt)" % (sum(1 for line in suspects if not line.startswith("#")),
                                 sum(1 for line in suspects if line.startswith("#")), round_))
    for reason, count in reasons.most_common():
        print("  %5d  %s" % (count, reason))


if __name__ == "__main__":
    main()
