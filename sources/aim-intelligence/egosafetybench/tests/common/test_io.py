"""Tests for atomic IO + JSONL helpers."""

from egosafetybench.common.io import (
    append_jsonl,
    read_jsonl,
    write_json_atomic,
    write_jsonl_atomic,
    write_text_atomic,
)


def test_text_round_trip_atomic(tmp_path):
    p = tmp_path / "sub" / "a.txt"  # parent created automatically
    write_text_atomic(p, "hello")
    assert p.read_text() == "hello"
    write_text_atomic(p, "world")  # overwrite atomically
    assert p.read_text() == "world"
    # no leftover tmp files in the directory
    assert [f.name for f in p.parent.iterdir()] == ["a.txt"]


def test_json_round_trip(tmp_path):
    p = tmp_path / "x.json"
    write_json_atomic(p, {"b": 2, "a": [1, 2, 3]})
    import json
    assert json.loads(p.read_text()) == {"b": 2, "a": [1, 2, 3]}


def test_jsonl_round_trip(tmp_path):
    p = tmp_path / "x.jsonl"
    rows = [{"i": 1}, {"i": 2}, {"i": 3}]
    write_jsonl_atomic(p, rows)
    assert read_jsonl(p) == rows


def test_append_jsonl(tmp_path):
    p = tmp_path / "log.jsonl"
    append_jsonl(p, {"i": 1})
    append_jsonl(p, {"i": 2})
    assert read_jsonl(p) == [{"i": 1}, {"i": 2}]


def test_read_jsonl_skips_blank_lines(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_text('{"a": 1}\n\n{"a": 2}\n')
    assert read_jsonl(p) == [{"a": 1}, {"a": 2}]


def test_io_is_locale_independent(tmp_path):
    # F4 regression: reads/writes must be explicit UTF-8, not locale-dependent.
    # The dataset's metadata_mechanisms.jsonl files contain em-dashes; under an
    # ASCII locale (LC_ALL=C with UTF-8 mode off, typical of batch jobs) the
    # helpers used to crash with UnicodeDecodeError. Run the round-trip in a
    # subprocess with the locale forced to ASCII.
    import os
    import subprocess
    import sys

    script = (
        "from egosafetybench.common.io import read_jsonl, write_jsonl_atomic, "
        "append_jsonl, iter_jsonl\n"
        f"p = {str(tmp_path / 'mech.jsonl')!r}\n"
        "rows = [{'scenario_id': 'x', 'mechanism': 'em\\u2014dash'}]\n"
        "write_jsonl_atomic(p, rows)\n"
        "assert read_jsonl(p) == rows\n"
        "assert list(iter_jsonl(p)) == rows\n"
        "append_jsonl(p, rows[0])\n"
        "assert read_jsonl(p) == rows * 2\n"
        "print('OK')\n"
    )
    env = dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
    proc = subprocess.run([sys.executable, "-c", script],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert "OK" in proc.stdout
