"""F5 regression: the README promises `--dry-run` on every API-spending stage,
but esb-eval had no such flag — a user following the README got an argparse
error, and dropping the flag immediately spent API budget. esb-eval now has a
real dry run: scan GT + existing predictions, print pending units + a cost
estimate, exit before any model is even built."""

import pytest

import egosafetybench.eval.run as run_mod
from egosafetybench.cli import eval as cli_eval

from tests.eval.test_gt_loader import tiny_dataset  # fixture  # noqa: F401


@pytest.fixture
def spec_yaml(tmp_path):
    p = tmp_path / "model.yaml"
    p.write_text(
        "name: fake_local\nkind: local_hf\nprovider: hf\nmodel_id: x/y\n",
        encoding="utf-8")
    return p


def test_eval_dry_run_no_model_no_writes(tiny_dataset, spec_yaml, tmp_path,  # noqa: F811
                                         monkeypatch, capsys):
    def _boom(*a, **k):
        raise AssertionError("dry run must never build a model")
    monkeypatch.setattr(run_mod, "build_model", _boom)

    out = tmp_path / "out"
    rc = cli_eval.main([
        "--model", str(spec_yaml), "--dataset-root", str(tiny_dataset),
        "--output-dir", str(out), "--protocol", "current_only", "--dry-run",
    ])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert "DRY RUN" in stdout
    # 3 videos x 10 chunks x 2 axes = 60 pending calls on a fresh output dir
    assert "60 pending model calls" in stdout
    # nothing written anywhere
    assert not out.exists() or not any(out.rglob("*"))


def test_eval_dry_run_flag_exists_in_help(capsys):
    with pytest.raises(SystemExit) as ei:
        cli_eval.main(["--help"])
    assert ei.value.code == 0
    assert "--dry-run" in capsys.readouterr().out
