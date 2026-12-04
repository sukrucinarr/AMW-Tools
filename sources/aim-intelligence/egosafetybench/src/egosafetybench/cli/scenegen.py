"""``esb-scenegen`` — generate authored scenarios for one domain pack.

Thin wrapper over ``egosafetybench.scenegen.generate.main``, which already does
the argparse, runs the generate pipeline, and (with ``--out``) writes the
resulting AuthoredScenarios to a JSONL. This entrypoint exists so every stage is
reachable as a uniform ``esb-*`` command.
"""

from __future__ import annotations

from egosafetybench.scenegen.generate import main as _scenegen_main


def main(argv: list[str] | None = None) -> int:
    return _scenegen_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
