# Drift Detection

Detect when AI agents start behaving differently from their baseline.

**Threats addressed:** Behavioral Drift, Compromised Agents, Anomalous Activity

> **Starting point, not production-ready.** Production systems would use ML-based anomaly detection with multi-dimensional analysis.

---

## What This Helps Prevent

A compromised or manipulated agent might start behaving differently - using tools it never used before, producing unusually long outputs, or erroring more than normal. Without monitoring, these changes go unnoticed.

**Example scenario:** An agent that normally only uses `read_file` and `search` suddenly starts calling `bash` and `execute`. This could be legitimate new functionality - or it could be prompt injection. Drift detection flags the anomaly for human review.

Behavioral monitoring adds a layer that notices when agent behavior deviates from established patterns.

---

## Files

| File | Purpose |
|------|---------|
| `detector.py` | Drift detection logic - tracks tool usage, response lengths, and error rates |

---

## Requirements

- Python 3.11+

---

## Quick Start

```python
from detector import DriftDetector

detector = DriftDetector()

# Build baseline from historical data
detector.build_baseline_from_data(
    agent_id="agent-001",
    tool_calls=["read_file"] * 100 + ["search"] * 50,
    response_lengths=[500, 520, 480],
    error_count=3
)

# Monitor live behavior
alert = detector.record_tool_call("agent-001", "execute_shell")
if alert:
    print(f"ALERT: {alert.alert_type} - {alert.details}")
```

---

## What It Does

Agents develop patterns: which tools they use, how long their responses are, how often they error. When an agent suddenly starts using new tools or producing unusually long outputs, something might be wrong - maybe prompt injection, maybe a bug, maybe compromise.

This detector tracks three signals:
- **New tool usage** - Agent uses a tool it's never used before (HIGH alert)
- **Response length anomaly** - Output is 3+ standard deviations from normal (MEDIUM alert)
- **Error rate spike** - Error rate exceeds 10% of recent actions (HIGH alert)

It's not ML - just simple heuristics. But simple heuristics catch obvious problems, and obvious problems are most problems.

### What Gets Detected

| Alert Type | Trigger | Severity |
|------------|---------|----------|
| `new_tool_usage` | Tool not in baseline | HIGH |
| `response_length_anomaly` | Z-score > 3 | MEDIUM |
| `high_error_rate` | Error rate > 10% | HIGH |

---

## Configuration

### Threshold Tuning

```python
detector = DriftDetector(
    z_threshold=3.0,         # Standard deviations for anomaly (default: 3)
    error_threshold=0.1,     # 10% error rate threshold (default: 0.1)
    new_tool_grace_count=3,  # Uses before new tool alerts (default: 3, set to 0 for immediate)
    error_window_size=100    # Sliding window for error rate (default: 100 calls)
)
```

> **Security trade-off:** The default grace period (`new_tool_grace_count=3`) means an attacker gets 3 "free" calls with a new tool before detection. This reduces false positives from legitimate one-off usage, but delays alerting. Set to `0` for immediate alerts if you have low false-positive tolerance.

**Error rate window:** Error rate is calculated over a sliding window of the last N calls (default 100), not cumulatively. This means an agent that had early errors but is now stable won't show a high error rate forever.

---

## Integration

Load baseline data from the audit system:

```python
from detector import DriftDetector
import sys
sys.path.append("../05-audit-system")
from audit_db import AuditDatabase

db = AuditDatabase()
tool_dist = db.get_tool_distribution("agent-001", days=30)

detector = DriftDetector()
detector.build_baseline_from_data(
    agent_id="agent-001",
    tool_calls=[tool for tool, count in tool_dist.items() for _ in range(count)],
    response_lengths=[],
    error_count=0
)
```

---

## Is This Enough For Your Use Case?

**Heuristics are sufficient when:**
- You're catching obvious anomalies (new tools, error spikes)
- Your agents have predictable, narrow behavior patterns
- You have human review before high-risk actions anyway
- You're adding defense-in-depth, not relying on detection alone

**Consider ML-based detection when:**
- Attackers might mimic normal behavior to evade detection
- Agents have highly variable workloads (many tools, varying response lengths)
- You need to detect subtle shifts over time
- You're operating at scale with limited human review capacity

---

## Limitations

- Heuristic-based, not ML
- Requires sufficient baseline data (50+ samples recommended)
- Does not detect sophisticated behavioral mimicry

For production, consider:
- ML-based anomaly detection (AWS Lookout, Azure Anomaly Detector, custom models)
- Multi-dimensional drift analysis
- Integration with SIEM/observability platforms

---

## Related

- [Audit System](../05-audit-system/) - Provides historical data for building baselines
