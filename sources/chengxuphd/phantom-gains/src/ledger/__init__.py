"""The transition ledger behind *Phantom Gains: Auditing Self-Improvement Against a
Measured Null*.

Records are the only primary artifact: nothing is computed during evaluation, and every
metric, table and figure in the paper is derived from stored records afterwards. See the
paper for the design and `README.md` for how to reproduce a number from the released
counts.
"""

from .ledger import (
    LedgerSummary,
    NoiseFloor,
    StateBand,
    Trajectory,
    build_ledger,
    measure_noise_floor,
)
from .records import (
    MODE_GREEDY,
    MODE_SAMPLED,
    RecordWriter,
    SampleRecord,
    read_records,
    write_json_atomic,
)

__all__ = [
    "LedgerSummary",
    "NoiseFloor",
    "StateBand",
    "Trajectory",
    "build_ledger",
    "measure_noise_floor",
    "MODE_GREEDY",
    "MODE_SAMPLED",
    "RecordWriter",
    "SampleRecord",
    "read_records",
    "write_json_atomic",
]
