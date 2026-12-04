#!/usr/bin/env python3
"""
Behavior Drift Detector for Agentic AI

Monitors agent behavior and alerts when patterns change unexpectedly.

How it works:
1. Build a baseline from historical data (tool usage, response lengths, error rates)
2. Record live actions and compare against baseline
3. Alert when something deviates significantly

Detection methods:
- New tool usage: Tools not seen in baseline → HIGH alert
- Response anomaly: Z-score > 3 from mean response length → MEDIUM alert
- Error rate spike: Error rate exceeds threshold → HIGH alert

This is heuristic-based (no ML) - simple but effective for obvious anomalies.
"""

import json
import re
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, List, Dict
from collections import defaultdict


# Known/expected tool names for validation
KNOWN_TOOLS = {
    "read_file", "write_file", "search", "grep", "bash",
    "edit_file", "list_files", "glob", "execute"
}


@dataclass
class DriftAlert:
    agent_id: str
    alert_type: str
    severity: str  # low, medium, high
    details: dict
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class AgentBaseline:
    """Baseline metrics for an agent."""
    tool_distribution: Dict[str, float] = field(default_factory=dict)
    response_length_mean: float = 0.0
    response_length_std: float = 0.0
    error_rate: float = 0.0
    sample_count: int = 0


class DriftDetector:
    """
    Detects behavioral drift in AI agents.

    Tracks:
    - Tool call distribution
    - Response length patterns
    - Error rates
    """

    MAX_HISTORY = 10000  # Prevent unbounded memory growth

    def __init__(self, z_threshold: float = 3.0, error_threshold: float = 0.1, new_tool_grace_count: int = 3, error_window_size: int = 100) -> None:
        self.baselines: Dict[str, AgentBaseline] = {}
        self.z_threshold = z_threshold
        self.error_threshold = error_threshold
        self.new_tool_grace_count = new_tool_grace_count
        self.error_window_size = error_window_size  # Sliding window for error rate calculation
        self.alerts: List[DriftAlert] = []

        # Current session tracking
        self._tool_calls: Dict[str, List[str]] = defaultdict(list)
        self._response_lengths: Dict[str, List[int]] = defaultdict(list)
        self._error_counts: Dict[str, List[datetime]] = defaultdict(list)
        self._new_tool_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self._recent_calls_with_errors: Dict[str, List[bool]] = defaultdict(list)  # Track success/error per call

    def _trim_history(self, agent_id: str) -> None:
        """Trim history to prevent unbounded memory growth."""
        if len(self._tool_calls[agent_id]) > self.MAX_HISTORY:
            self._tool_calls[agent_id] = self._tool_calls[agent_id][-self.MAX_HISTORY:]
        if len(self._response_lengths[agent_id]) > self.MAX_HISTORY:
            self._response_lengths[agent_id] = self._response_lengths[agent_id][-self.MAX_HISTORY:]
        if len(self._recent_calls_with_errors[agent_id]) > self.MAX_HISTORY:
            self._recent_calls_with_errors[agent_id] = self._recent_calls_with_errors[agent_id][-self.MAX_HISTORY:]

    def set_baseline(self, agent_id: str, baseline: AgentBaseline) -> None:
        """Set baseline from historical data."""
        self.baselines[agent_id] = baseline

    def build_baseline_from_data(
        self,
        agent_id: str,
        tool_calls: List[str],
        response_lengths: List[int],
        error_count: int
    ) -> AgentBaseline:
        """Build baseline from historical data."""
        total_tools = len(tool_calls)
        tool_counts = defaultdict(int)
        for tool in tool_calls:
            tool_counts[tool] += 1

        baseline = AgentBaseline(
            tool_distribution={k: v/total_tools for k, v in tool_counts.items()} if total_tools > 0 else {},
            response_length_mean=statistics.mean(response_lengths) if response_lengths else 0,
            response_length_std=statistics.stdev(response_lengths) if len(response_lengths) > 1 else 0,
            error_rate=error_count / total_tools if total_tools > 0 else 0,
            sample_count=total_tools
        )
        self.baselines[agent_id] = baseline
        return baseline

    def record_tool_call(self, agent_id: str, tool_name: str) -> Optional[DriftAlert]:
        """Record a tool call with validated tool name."""
        # Normalize and sanitize - keep actual name for forensics
        # Only allow alphanumeric, underscore, hyphen to prevent log injection
        normalized_tool = tool_name.lower().strip()
        sanitized_tool = re.sub(r'[^a-z0-9_\-]', '_', normalized_tool)[:64]  # Limit length too
        display_name = sanitized_tool

        self._tool_calls[agent_id].append(display_name)
        self._recent_calls_with_errors[agent_id].append(False)  # Record successful call
        self._trim_history(agent_id)

        baseline = self.baselines.get(agent_id)
        if not baseline or not baseline.tool_distribution:
            return None

        # Check for new tool usage
        if display_name not in baseline.tool_distribution:
            self._new_tool_counts[agent_id][display_name] += 1

            # Only alert after grace period
            if self._new_tool_counts[agent_id][display_name] > self.new_tool_grace_count:
                alert = DriftAlert(
                    agent_id=agent_id,
                    alert_type="new_tool_usage",
                    severity="high",
                    details={"tool": display_name, "message": "Tool not in baseline"}
                )
                self.alerts.append(alert)
                return alert
            # First few times: no alert (grace period)

        return None

    def record_response(self, agent_id: str, response_length: int) -> Optional[DriftAlert]:
        """Record response length and check for anomaly."""
        self._response_lengths[agent_id].append(response_length)
        self._trim_history(agent_id)

        baseline = self.baselines.get(agent_id)
        if not baseline or baseline.response_length_std == 0:
            return None

        # Z-score check
        z_score = abs(response_length - baseline.response_length_mean) / baseline.response_length_std

        if z_score > self.z_threshold:
            alert = DriftAlert(
                agent_id=agent_id,
                alert_type="response_length_anomaly",
                severity="medium",
                details={
                    "length": response_length,
                    "z_score": round(z_score, 2),
                    "baseline_mean": round(baseline.response_length_mean, 2)
                }
            )
            self.alerts.append(alert)
            return alert

        return None

    def record_error(self, agent_id: str) -> Optional[DriftAlert]:
        """Record an error and check rate using sliding window."""
        self._error_counts[agent_id].append(datetime.now(timezone.utc))

        # Mark the most recent call as an error (if there is one)
        # This replaces the False we added in record_tool_call
        if self._recent_calls_with_errors[agent_id]:
            self._recent_calls_with_errors[agent_id][-1] = True

        # Trim error history to match tool call window
        if len(self._error_counts[agent_id]) > self.MAX_HISTORY:
            self._error_counts[agent_id] = self._error_counts[agent_id][-self.MAX_HISTORY:]

        # Use sliding window for error rate calculation
        recent_calls = self._recent_calls_with_errors[agent_id][-self.error_window_size:]
        window_size = len(recent_calls)

        if window_size < 10:
            return None

        error_count_in_window = sum(recent_calls)
        error_rate = error_count_in_window / window_size

        if error_rate > self.error_threshold:
            alert = DriftAlert(
                agent_id=agent_id,
                alert_type="high_error_rate",
                severity="high",
                details={
                    "error_rate": round(error_rate, 3),
                    "errors_in_window": error_count_in_window,
                    "window_size": window_size,
                    "total_errors": len(self._error_counts[agent_id]),
                    "total_calls": len(self._tool_calls[agent_id])
                }
            )
            self.alerts.append(alert)
            return alert

        return None

    def get_alerts(self, agent_id: str = None, severity: str = None) -> List[DriftAlert]:
        """Get alerts, optionally filtered."""
        alerts = self.alerts
        if agent_id:
            alerts = [a for a in alerts if a.agent_id == agent_id]
        if severity:
            alerts = [a for a in alerts if a.severity == severity]
        return alerts

    def get_summary(self, agent_id: str) -> dict:
        """Get drift detection summary for an agent."""
        return {
            "agent_id": agent_id,
            "has_baseline": agent_id in self.baselines,
            "tool_calls_recorded": len(self._tool_calls[agent_id]),
            "responses_recorded": len(self._response_lengths[agent_id]),
            "errors_recorded": len(self._error_counts[agent_id]),
            "alerts_count": len([a for a in self.alerts if a.agent_id == agent_id]),
            "high_severity_alerts": len([a for a in self.alerts if a.agent_id == agent_id and a.severity == "high"])
        }


if __name__ == "__main__":
    # Demo
    detector = DriftDetector()

    # Build baseline from historical data
    detector.build_baseline_from_data(
        agent_id="agent-001",
        tool_calls=["read_file"] * 50 + ["search"] * 30 + ["write_file"] * 20,
        response_lengths=[500 + i % 100 for i in range(100)],
        error_count=2
    )

    print("Baseline set:", detector.baselines["agent-001"])

    # Simulate normal behavior
    detector.record_tool_call("agent-001", "read_file")
    detector.record_response("agent-001", 520)

    # Simulate anomalous behavior
    alert1 = detector.record_tool_call("agent-001", "execute_shell")  # New tool
    alert2 = detector.record_response("agent-001", 5000)  # 10x normal

    print("\nAlerts generated:")
    for alert in detector.get_alerts():
        print(f"  [{alert.severity.upper()}] {alert.alert_type}: {alert.details}")
