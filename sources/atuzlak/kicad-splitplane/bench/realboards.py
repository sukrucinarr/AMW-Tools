#!/usr/bin/env python3
"""Run kicad-splitplane on real open-source boards.

  fetch  Search GitHub for KiCad projects with inner layers and download one
         board file per repository into DIR (needs the `gh` CLI, logged in).
  run    For every downloaded board: take the supply nets that have at least
         two vias / through-hole pads, split an inner layer among them with
         the default settings, and record the outcome.
  table  Summary.

The boards are other people's designs: they are downloaded to DIR, which
should be outside this repository, and are not redistributed. Only the list of
sources and the outcomes are written to the results file.

    python bench/realboards.py fetch DIR
    python bench/realboards.py fetch DIR --like bench/results/real.jsonl   # the same boards as that run
    python bench/realboards.py run DIR --out bench/results/real.jsonl
    python bench/realboards.py table bench/results/real.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections import Counter
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

QUERIES = ["kicad 4-layer", "kicad 4 layer pcb", "kicad four layer", "kicad 6-layer", "kicad 6 layer pcb",
           "topic:kicad topic:pcb", "topic:kicad topic:hardware", "topic:kicad-pcb", "topic:open-hardware kicad",
           "kicad stm32 board", "kicad fpga board", "kicad esp32 board", "kicad rp2040 board",
           "kicad raspberry pi compute module carrier", "kicad sdr", "kicad motor controller",
           "kicad usb hub", "kicad dev board", "kicad flight controller", "kicad imx", "kicad ethernet board"]
SKIP = re.compile(r"backup|-bak|/lib|librar|footprint|template|panel|test|example|old|archive|deprecated", re.I)


def gh(*args):
    r = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def fetch_listed(a):
    """Download the boards a results file lists (repository and path), so a
    later run uses the same boards as an earlier one."""
    os.makedirs(a.dir, exist_ok=True)
    index = {}
    for row in map(json.loads, open(a.like)):
        full, path = row["repo"], row["path"]
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{full}__{os.path.basename(path)}")
        url = f"https://raw.githubusercontent.com/{full}/HEAD/{quote(path)}"
        r = subprocess.run(["curl", "-sSfL", "--max-time", "120", "-o", os.path.join(a.dir, name), "--", url])
        index[full] = None if r.returncode else {"file": name, "path": path, "branch": "HEAD", "stars": row.get("stars", 0)}
    json.dump(index, open(os.path.join(a.dir, "index.json"), "w"), indent=1)
    print(f"{sum(1 for v in index.values() if v)} of {len(index)} boards in {a.dir}")


def fetch(a):
    if a.like:
        return fetch_listed(a)
    os.makedirs(a.dir, exist_ok=True)
    index_path = os.path.join(a.dir, "index.json")
    index = json.load(open(index_path)) if os.path.exists(index_path) else {}
    repos = {}
    for q in QUERIES:
        res = gh("-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "sort=stars", "-f", "per_page=60")
        for it in (res or {}).get("items", []):
            repos.setdefault(it["full_name"], (it["default_branch"], it["stargazers_count"]))
        time.sleep(2.5)                                  # search API: 30 requests a minute
    print(f"{len(repos)} repositories", flush=True)
    for i, (full, (branch, stars)) in enumerate(sorted(repos.items(), key=lambda t: -t[1][1])):
        if full in index or sum(1 for v in index.values() if v) >= a.max:
            continue
        tree = gh(f"repos/{full}/git/trees/{branch}?recursive=1")
        cands = [t for t in (tree or {}).get("tree", [])
                 if t["path"].endswith(".kicad_pcb") and not SKIP.search("/" + t["path"])
                 and 30_000 < t.get("size", 0) < 12_000_000]
        index[full] = None
        # The largest board file of the repository that has inner copper layers.
        for t in sorted(cands, key=lambda t: -t["size"])[:3]:
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{full}__{os.path.basename(t['path'])}")
            dest = os.path.join(a.dir, name)
            url = f"https://raw.githubusercontent.com/{full}/{quote(branch)}/{quote(t['path'])}"
            r = subprocess.run(["curl", "-sSfL", "--max-time", "120", "-o", dest, "--", url])
            if r.returncode:
                continue
            head = open(dest, errors="replace").read(20000)
            if "In1.Cu" in head or "In2.Cu" in head:
                index[full] = {"file": name, "path": t["path"], "branch": branch, "stars": stars}
                break
            os.remove(dest)
        json.dump(index, open(index_path, "w"), indent=1)
        if i % 20 == 0:
            print(f"{i}/{len(repos)} repositories, {sum(1 for v in index.values() if v)} boards", flush=True)
    print(f"{sum(1 for v in index.values() if v)} boards in {a.dir}")


class Timeout(Exception):
    pass


def joined(sp, pieces, seeds, net, holes):
    """How many of the net's vias / pads sit on its largest piece of copper."""
    from shapely.geometry import Point
    hit = Counter()
    for x, y, n in seeds:
        if n != net or not pieces:
            continue
        p = Point(x, y)
        i = min(range(len(pieces)), key=lambda i: pieces[i].distance(p))
        if pieces[i].distance(p) <= sp._seed_reach(x, y, net, holes, 0.5) + 0.15:
            hit[i] += 1
    return max(hit.values(), default=0)


def designer_copper(sp, board, table, layer, nets):
    """The copper the designer's own zones of these nets fill on the layer
    (only if the board file was saved with its fills)."""
    from shapely.geometry import Polygon
    copper = {}
    for z in sp.children(board, "zone"):
        name = sp.net_name(sp.child(z, "net"), table)
        if not name and sp.child(z, "net_name"):
            name = sp.child(z, "net_name")[1]
        if name not in nets:
            continue
        for fp in sp.children(z, "filled_polygon"):
            lay = sp.child(fp, "layer")
            if (lay and lay[1] != layer) or (not lay and layer not in (sp.child(z, "layer") or sp.child(z, "layers") or [])):
                continue
            pts = [(float(p[1]), float(p[2])) for p in sp.children(sp.child(fp, "pts"), "xy")]
            if len(pts) >= 3:
                copper.setdefault(name, []).append(Polygon(pts).buffer(0))
    return copper


def _alarm(*_):
    raise Timeout()


def run_one(job):
    full, meta, folder, limit, retry = job
    import kicad_splitplane as sp
    from splitbench import classify
    out = {"repo": full, "path": meta["path"], "stars": meta["stars"]}
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(limit)
    t = time.time()
    try:
        text = open(os.path.join(folder, meta["file"]), encoding="utf-8", errors="replace").read()
        board = sp.parse_sexpr(text)
        inner = [l for l in sp.copper_layers(board) if l.startswith("In")]
        if not inner:
            return {**out, "skip": "no inner layer"}
        # Most pads first; by name among equals, so the choice is the same on every run.
        cands = sorted(sp.list_power_candidates(text), key=lambda t: (-(t[1] + t[2]), t[0]))
        nets = [n for n, tht, _ in cands if tht >= 2][:6]
        if len(nets) < 2:
            return {**out, "skip": "fewer than two supply nets with vias"}
        # A layer the designer already split among these nets is a board where
        # a split exists in practice; otherwise the second inner layer.
        table = sp.net_table(board)
        zoned = {l: set() for l in inner}
        for z in sp.children(board, "zone"):
            name = sp.net_name(sp.child(z, "net"), table)
            if not name and sp.child(z, "net_name"):
                name = sp.child(z, "net_name")[1]
            for l in (sp.child(z, "layer") or sp.child(z, "layers") or [])[1:]:
                if l in zoned and name in nets:
                    zoned[l].add(name)
        layer = max(inner, key=lambda l: len(zoned[l]))
        designer_split = len(zoned[layer]) >= 2
        if designer_split:
            nets = [n for n in nets if n in zoned[layer]]
        else:
            layer = inner[min(1, len(inner) - 1)]
        out.update(layer=layer, k=len(nets), designer_split=designer_split)
        if designer_split:                               # the hand-made split, by the same measures
            from shapely.ops import unary_union
            seeds, holes = sp.collect_seeds(board, layer, set(nets)), sp.collect_holes(board, layer)
            copper = designer_copper(sp, board, table, layer, nets)
            if copper:
                cu = {n: unary_union(copper.get(n, [])) for n in nets}
                out["designer"] = {
                    "joined": sum(joined(sp, sp._parts(cu[n]), seeds, n, holes) for n in nets),
                    "seeds": len(seeds),
                    "necks": sum(len(sp._parts(c.buffer(-0.5).buffer(0.5))) > len(sp._parts(c))
                                 for c in cu.values() if not c.is_empty)}
        r = sp.compute(text, layer, nets, retry=retry)
        b = r.outline.bounds
        gap = r.params["gap"]
        if any("width first" in line for line in r.log):  # the second attempt was the better one
            out["width_first"] = True
        out.update(ok=bool(r.ok), kinds=classify(r.log), seeds=len(r.seeds), holes=len(r.holes),
                   size=[round(b[2] - b[0], 1), round(b[3] - b[1], 1)],
                   joined=sum(joined(sp, sp.simulate_fill(r.regions[n], n, r.holes, gap / 2, seeds=r.seeds),
                                     r.seeds, n, r.holes) for n in r.regions))
    except Timeout:
        out.update(ok=False, kinds=["timeout"])
    except ValueError as e:                              # input the tool does not accept
        out["skip"] = "input: " + str(e)[:80]
    except Exception as e:
        out.update(ok=False, kinds=["crash:" + type(e).__name__])
    finally:
        signal.alarm(0)
    out["t"] = round(time.time() - t, 1)
    return out


def run(a):
    from multiprocessing import Pool
    index = json.load(open(os.path.join(a.dir, "index.json")))
    todo = [(full, meta, a.dir, a.limit, not a.no_retry) for full, meta in index.items() if meta]
    with Pool(a.jobs) as pool, open(a.out, "w") as f:
        for i, res in enumerate(pool.imap_unordered(run_one, todo), 1):
            f.write(json.dumps(res) + "\n")
            f.flush()
            print(f"{i}/{len(todo)} {res['repo']}: " + (res.get("skip") or ("solved" if res["ok"] else "not solved " + ",".join(res["kinds"]))), flush=True)
    table(a.out)


def table(path):
    from splitbench import wilson
    rows = [json.loads(l) for l in open(path)]
    used = [r for r in rows if "skip" not in r]
    print(f"\n{len(rows)} boards, {len(used)} usable; skipped: "
          + ", ".join(f"{c} {k}" for k, c in Counter(r["skip"].split(":")[0] for r in rows if "skip" in r).items()))

    def line(name, rs):
        if not rs:
            return
        ok = sum(r["ok"] for r in rs)
        lo, hi = wilson(ok, len(rs))
        kinds = Counter(k for r in rs if not r["ok"] for k in r["kinds"])
        print(f"  {name:34s} {len(rs):4d}  {100 * ok / len(rs):5.1f}%  {100 * lo:4.0f}-{100 * hi:3.0f}%  "
              + ", ".join(f"{k} {c}" for k, c in kinds.most_common()))
    print("  " + " " * 34 + "    n  solved    95% CI  failures")
    done = [r for r in used if "joined" in r]
    if done:
        print(f"  vias joined to their net's main zone: {sum(r['joined'] for r in done)} of "
              f"{sum(r['seeds'] for r in done)} ({100 * sum(r['joined'] for r in done) / sum(r['seeds'] for r in done):.0f}%) "
              f"on the {len(done)} boards with a result; all vias joined on {sum(r['joined'] == r['seeds'] for r in done)} boards")
    both = [r for r in done if "designer" in r]
    if both:
        tj, ds = sum(r["joined"] for r in both), sum(r["seeds"] for r in both)
        dj = sum(r["designer"]["joined"] for r in both)
        print(f"  {len(both)} boards with a hand-made split: the tool joins {100 * tj / ds:.0f}% of the vias, "
              f"the designer's copper {100 * dj / ds:.0f}%; all vias joined: tool {sum(r['joined'] == r['seeds'] for r in both)}, "
              f"designer {sum(r['designer']['joined'] == r['designer']['seeds'] for r in both)} boards; "
              f"no neck under 1 mm: tool {sum('neck' not in r['kinds'] for r in both)}, "
              f"designer {sum(r['designer']['necks'] == 0 for r in both)} boards")
    line("all usable boards", used)
    line("layer already split by designer", [r for r in used if r.get("designer_split")])
    line("other boards", [r for r in used if not r.get("designer_split")])
    for k in sorted({r["k"] for r in used}):
        line(f"{k} nets", [r for r in used if r["k"] == k])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("dir")
    f.add_argument("--max", type=int, default=150)
    f.add_argument("--like", metavar="RESULTS", help="download the boards listed in this results file instead of searching")
    r = sub.add_parser("run")
    r.add_argument("dir")
    r.add_argument("--out", default="bench/results/real.jsonl")
    r.add_argument("--jobs", type=int, default=os.cpu_count())
    r.add_argument("--limit", type=int, default=600, help="seconds per board")
    r.add_argument("--no-retry", action="store_true", help="only the first attempt (to compare results and runtime)")
    t = sub.add_parser("table")
    t.add_argument("path")
    a = ap.parse_args()
    {"fetch": fetch, "run": run, "table": lambda a: table(a.path)}[a.cmd](a)


if __name__ == "__main__":
    main()
