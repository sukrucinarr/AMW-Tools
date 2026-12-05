"""Make `src/` importable without installing, so a fresh clone can run the tests.

`pip install -e .` is still the documented path; this exists so that `pytest tests/` in a
clone does the obvious thing.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
