"""Optional current check: is each zone wide enough for its current? It only
adds log lines and a result entry; the zones never change."""
import json, os, shutil, subprocess, sys
HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")
sys.path[:0] = [ROOT, HERE]
import pytest
import kicad_splitplane as sp
import stress_board as sb
from shapely.geometry import Point
from shapely.ops import unary_union

DEMO = open(os.path.join(ROOT, "examples", "demo_board.kicad_pcb"), encoding="utf-8").read()
NETS = ["+5V", "+3V3", "+1V8"]


def test_ipc_2221_widths():
    assert abs(sp.width_for_current(1) - 0.78) < 0.01            # 1 A, inner, 35 um, 10 K: about 31 mil
    assert abs(sp.width_for_current(1, inner=False) - 0.30) < 0.01
    assert abs(sp.width_for_current(1, 17.5) - 2 * sp.width_for_current(1, 35)) < 1e-9   # half the copper, twice the width
    assert sp.width_for_current(3) > sp.width_for_current(2) > sp.width_for_current(1)
    assert sp.width_for_current(2, temp_rise=20) < sp.width_for_current(2, temp_rise=10)


def test_parse_currents():
    assert sp.parse_currents(["+5V=3", "+3V3=1.5"]) == {"+5V": 3.0, "+3V3": 1.5}
    assert sp.parse_currents("+5V=3, +3V3=1.5") == {"+5V": 3.0, "+3V3": 1.5}
    assert sp.parse_currents(None) == {} and sp.parse_currents("") == {}
    for bad in ["5V", "=3", "5V=x", "5V=0", "5V=-1"]:
        with pytest.raises(ValueError, match="NET=AMPS"):
            sp.parse_currents([bad])


def test_copper_thickness_from_the_stackup():
    board = sp.parse_sexpr('(kicad_pcb (setup (stackup (layer "F.Cu" (type "copper") (thickness 0.035))'
                           ' (layer "In2.Cu" (type "copper") (thickness 0.0175)))))')
    assert sp.copper_thickness(board, "In2.Cu") == 17.5
    assert sp.copper_thickness(board, "In1.Cu") is None
    assert sp.copper_thickness(sp.parse_sexpr("(kicad_pcb)"), "In2.Cu") is None


def test_without_currents_nothing_changes():
    plain = sp.compute(DEMO, "In2.Cu", NETS)
    asked = sp.compute(DEMO, "In2.Cu", NETS, currents={"+5V": 1})
    assert plain.currents is None and "currents" not in sp.summary(plain)
    assert all(asked.regions[n].equals(plain.regions[n]) for n in NETS)     # same zones
    assert asked.log[:len(plain.log)] == plain.log                          # one line added, none changed
    assert len(asked.log) == len(plain.log) + 1


def test_wide_enough():
    r = sp.compute(DEMO, "In2.Cu", NETS, currents={"+5V": 3, "+1V8": 0.5})
    assert r.ok and set(r.currents) == {"+5V", "+1V8"}
    c = r.currents["+5V"]
    assert c["ok"] and c["narrowest_mm"] is None and abs(c["needs_mm"] - 3.56) < 0.01
    assert any(l.startswith("+5V: 3 A needs 3.56 mm") for l in r.log)
    assert r.params["copper_um"] == 35.0                                   # the demo board has no stackup
    json.dumps(sp.summary(r))


def test_too_narrow_is_a_warning_with_the_width_found():
    r = sp.compute(sb.board_text(), "In2.Cu", sb.NETS, currents={"VDDA": 5})
    c = r.currents["VDDA"]                    # VDDA goes around the end of the pin header
    assert not r.ok and not c["ok"] and 2.0 < c["narrowest_mm"] < c["needs_mm"]
    line = next(l for l in r.log if l.startswith("! VDDA: 5 A needs"))
    assert f"narrows to about {c['narrowest_mm']:.2f} mm" in line
    # the same zones pass with a current they can carry
    assert sp.compute(sb.board_text(), "In2.Cu", sb.NETS, currents={"VDDA": 1}).ok


def test_thinner_copper_needs_more_width():
    r = sp.compute(DEMO, "In2.Cu", NETS, currents={"+1V8": 3}, copper_um=17.5)
    assert abs(r.currents["+1V8"]["needs_mm"] - 2 * 3.56) < 0.02 and r.params["copper_um"] == 17.5


def test_the_width_test_only_turns_from_yes_to_no():
    r = sp.compute(DEMO, "In2.Cu", NETS)
    for net in NETS:
        copper = unary_union(sp.simulate_fill(r.regions[net], net, r.holes, 0.25, seeds=r.seeds))
        pads = [(Point(x, y), sp._seed_reach(x, y, net, r.holes, 0.5)) for x, y, n in r.seeds if n == net]
        answers = [sp._joined_at_width(copper, pads, w / 4) for w in range(1, 60)]
        assert answers[0] and answers == sorted(answers, reverse=True)


def test_bad_input():
    with pytest.raises(ValueError, match="not among the nets"):
        sp.compute(DEMO, "In2.Cu", NETS, currents={"GND": 1})
    with pytest.raises(ValueError, match="above 0"):
        sp.compute(DEMO, "In2.Cu", NETS, currents={"+5V": 0})
    with pytest.raises(ValueError, match="above 0"):
        sp.compute(DEMO, "In2.Cu", NETS, currents={"+5V": 1}, copper_um=0)


def _cli(*args):
    p = subprocess.run([sys.executable, os.path.join(ROOT, "kicad_splitplane.py"), *args],
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def test_cli(tmp_path):
    board = str(tmp_path / "demo.kicad_pcb")
    shutil.copy(os.path.join(ROOT, "examples", "demo_board.kicad_pcb"), board)
    code, out, _ = _cli(board, "--nets", *NETS, "--current", "+5V=3", "+3V3=1", "--json")
    res = json.loads(out)
    assert code == 0 and res["ok"] and res["currents"]["+5V"]["ok"]
    code, out, _ = _cli(board, "--nets", *NETS, "--current", "+3V3=4", "--json")      # too much for that zone
    res = json.loads(out)
    assert code == 1 and not res["ok"] and res["currents"]["+3V3"]["narrowest_mm"] < res["currents"]["+3V3"]["needs_mm"]
    assert any("+3V3: 4 A needs" in w for w in res["warnings"])
    code, out, _ = _cli(board, "--nets", *NETS, "--json")                               # not asked for: no entry
    assert code == 0 and "currents" not in json.loads(out)
    code, _, err = _cli(board, "--nets", *NETS, "--current", "+5V")
    assert code != 0 and "NET=AMPS" in err


def test_mcp_tool(tmp_path):
    pytest.importorskip("mcp")
    import kicad_splitplane_mcp as server
    board = str(tmp_path / "demo.kicad_pcb")
    shutil.copy(os.path.join(ROOT, "examples", "demo_board.kicad_pcb"), board)
    res = server.split_plane(board, NETS, currents={"+5V": 3})
    assert res["ok"] and res["currents"]["+5V"]["ok"]
    assert "currents" not in server.split_plane(board, NETS, out_path=str(tmp_path / "b.kicad_pcb"))
