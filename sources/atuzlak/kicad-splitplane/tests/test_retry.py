"""More attempts when the split has warnings: the zones grown again width
first, then the paths routed again with a wider berth. Each is kept only if it
checks out better. A split without warnings is never touched."""
import json, os, subprocess, sys
HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")
sys.path[:0] = [ROOT, HERE, os.path.join(ROOT, "bench")]
import kicad_splitplane as sp
import splitbench
import stress_board as sb

DEMO = open(os.path.join(ROOT, "examples", "demo_board.kicad_pcb"), encoding="utf-8").read()
LAYER = "In2.Cu"


def planted(seed, pitch, k=3):
    """A benchmark board that has a valid split (bench/splitbench.py)."""
    return splitbench.make("planted", {"k": k, "pitch": pitch, "style": "maze", "density": 0.2}, seed)


def same(a, b):
    return a.ok == b.ok and a.log == b.log and all(a.regions[n].equals(b.regions[n]) for n in a.regions)


def test_a_split_without_warnings_is_not_touched():
    for text, nets in [(DEMO, ["+5V", "+3V3", "+1V8"]), (sb.board_text(), sb.NETS)]:
        on, off = sp.compute(text, LAYER, nets), sp.compute(text, LAYER, nets, retry=False)
        assert on.ok and same(on, off)
        assert not any("width first" in line for line in on.log)


def test_a_thin_neck_is_repaired():
    # Corridors twice the minimum width: with halfway borders one zone gets a
    # neck under 1 mm, although the board has a valid split.
    board = planted(12, 2.5)
    off = sp.compute(board["text"], LAYER, board["nets"], retry=False)
    on = sp.compute(board["text"], LAYER, board["nets"])
    assert not off.ok and any("neck" in line for line in off.log)
    assert on.ok, on.log
    assert sum("width first" in line for line in on.log) == 1
    assert sp.check(board["planted"], on.seeds, 1.0, [], on.holes, 0.5)     # the planted split is valid too


def test_a_squeezed_path_is_routed_again():
    # The first net takes the direct line between two vias of another net and
    # its zone is pinched off there. Routed again with a wider berth, it goes
    # around them.
    board = planted(7, 3.0)
    off = sp.compute(board["text"], LAYER, board["nets"], retry=False)
    on = sp.compute(board["text"], LAYER, board["nets"])
    assert any("islands" in line for line in off.log)
    assert on.ok, on.log
    assert sum("routed again with a wider berth" in line for line in on.log) == 1
    assert all(len(sp._parts(zone)) == 1 for zone in on.regions.values())


def test_routing_again_picks_its_own_order():
    # Two nets, cells of 2 mm. With the wider berth the first routing's order
    # (blue first) lets blue cut orange in two; orange first works.
    board = planted(27, 2.0, k=2)
    assert not sp.compute(board["text"], LAYER, board["nets"], retry=False).ok
    on = sp.compute(board["text"], LAYER, board["nets"])
    assert on.ok, on.log


def test_the_better_split_wins_not_the_second():
    # Whatever is returned is never worse than the usual split.
    def worst(log):
        bad = [line for line in log if line.startswith("!")]
        return sum("neck" not in line for line in bad), sum("neck" in line for line in bad)
    for seed, pitch in [(7, 2.5), (12, 2.5), (7, 3.0), (3, 2.5)]:
        board = planted(seed, pitch)
        off = sp.compute(board["text"], LAYER, board["nets"], retry=False)
        on = sp.compute(board["text"], LAYER, board["nets"])
        assert worst(on.log) <= worst(off.log)
        if not any("width first" in line for line in on.log):
            assert same(on, off)


def test_cli_switch(tmp_path):
    board = planted(12, 2.5)
    path = str(tmp_path / "board.kicad_pcb")
    open(path, "w", encoding="utf-8").write(board["text"])
    def run(*extra):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "kicad_splitplane.py"), path, "--nets", *board["nets"],
                            "--json", *extra], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout)
    code, res = run()
    assert code == 0 and res["ok"]
    code, res = run("--no-retry")
    assert code == 1 and not res["ok"]
