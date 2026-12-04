#!/usr/bin/env python3
"""Minimal example: store and retrieve memories using SDR-based similarity."""

from pathlib import Path
from tempfile import mkdtemp

from sdr_memory import SDRMemory

# Create a temporary store (use a persistent path for real applications)
db_path = Path(mkdtemp()) / "demo_memory.db"
store = SDRMemory(db_path)

# Store some facts
facts = [
    ("The database connection pool was exhausted after a traffic spike.", {"source": "ops"}),
    ("Authentication tokens expire after 24 hours by default.", {"source": "docs"}),
    ("The payment gateway returns error 503 during maintenance windows.", {"source": "incident"}),
    ("DNS resolution timeout was the root cause of the outage.", {"source": "postmortem"}),
    ("Disk usage on the primary replica exceeded 90% capacity.", {"source": "monitoring"}),
]

print(f"Storing {len(facts)} memories...\n")
for text, meta in facts:
    row_id = store.store(text, meta)
    print(f"  Stored id={row_id}: {text[:60]}...")

print(f"\nTotal memories: {store.count()}")

# Query for similar memories
from sdr_memory.sdr import sdr_from_text, unpack_bits, hamming_distance, SDR_BITS

query = "database timeout"
print(f'\nQuerying: "{query}"')
q_bits = sdr_from_text(query)

results = []
for row in store.all_rows():
    m_bits = unpack_bits(row.bitvec)
    dist = hamming_distance(q_bits, m_bits)
    score = 1.0 - (dist / SDR_BITS)
    results.append((score, row))

results.sort(key=lambda x: x[0], reverse=True)

print("\nTop 3 results:")
for score, row in results[:3]:
    print(f"  [{score:.4f}] {row.text[:70]}...")
