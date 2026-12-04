#!/usr/bin/env python3
"""
Agent Deployment Policy Enforcement

Controls how many agents can run and which types are allowed.

Use this to:
- Limit total agent count (prevent runaway spawning)
- Restrict agent types (only allow reader/writer, block admin)
- Require approval for high-privilege agent types
- Rate-limit agent deployments

The DeploymentEnforcer class tracks active agents and enforces
policies defined in a DeploymentPolicy dataclass.
"""

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, List, Dict
from collections import defaultdict


@dataclass
class DeploymentPolicy:
    """Policy configuration for agent deployment."""
    max_agents: int = 10
    max_agents_per_type: Dict[str, int] = field(default_factory=dict)
    allowed_types: List[str] = field(default_factory=lambda: ["reader", "writer", "researcher"])
    rate_limit_per_minute: int = 5
    require_approval_for: List[str] = field(default_factory=lambda: ["admin", "deployer"])


class DeploymentEnforcer:
    """Enforces agent deployment policies."""

    MAX_DEPLOYMENT_HISTORY = 1000  # Prevent unbounded memory growth

    def __init__(self, policy: DeploymentPolicy = None) -> None:
        self.policy = policy or DeploymentPolicy()
        self._active_agents: Dict[str, dict] = {}
        self._deployment_times: List[datetime] = []
        self._lock = threading.Lock()

    def _trim_deployment_times(self) -> None:
        """Trim deployment history to prevent unbounded memory growth."""
        if len(self._deployment_times) > self.MAX_DEPLOYMENT_HISTORY:
            self._deployment_times = self._deployment_times[-self.MAX_DEPLOYMENT_HISTORY:]

    def can_deploy(self, agent_type: str, agent_id: str, has_approval: bool = False) -> tuple[bool, str]:
        """
        Check if an agent can be deployed.

        Returns: (allowed: bool, reason: str)
        """
        # Check allowed types
        if self.policy.allowed_types and agent_type not in self.policy.allowed_types:
            return False, f"Agent type '{agent_type}' not in allowed list"

        # Check total agent limit
        if len(self._active_agents) >= self.policy.max_agents:
            return False, f"Max agents ({self.policy.max_agents}) reached"

        # Check per-type limit
        if agent_type in self.policy.max_agents_per_type:
            type_count = sum(1 for a in self._active_agents.values() if a["type"] == agent_type)
            if type_count >= self.policy.max_agents_per_type[agent_type]:
                return False, f"Max {agent_type} agents reached"

        # Check rate limit
        now = datetime.now(timezone.utc)
        recent = [t for t in self._deployment_times if (now - t).total_seconds() < 60]
        if len(recent) >= self.policy.rate_limit_per_minute:
            return False, "Rate limit exceeded"

        # Check approval requirement
        if agent_type in self.policy.require_approval_for:
            if not has_approval:
                return False, f"Agent type '{agent_type}' requires approval (pass has_approval=True)"

        return True, "Allowed"

    def deploy(self, agent_type: str, has_approval: bool = False) -> tuple[bool, str, Optional[str]]:
        """
        Deploy an agent of the given type.

        Returns: (allowed, reason, agent_id) - agent_id is server-generated

        Uses a lock to prevent TOCTOU race between can_deploy() check and
        state modification.
        """
        with self._lock:
            # Generate agent_id server-side - never accept from user
            agent_id = f"{agent_type}-{uuid.uuid4().hex[:8]}"

            allowed, reason = self.can_deploy(agent_type, agent_id, has_approval)
            if not allowed:
                return False, reason, None

            self._active_agents[agent_id] = {
                "type": agent_type,
                "deployed_at": datetime.now(timezone.utc).isoformat()
            }
            self._deployment_times.append(datetime.now(timezone.utc))
            self._trim_deployment_times()
            return True, "Deployed", agent_id

    def terminate(self, agent_id: str) -> bool:
        """Terminate an agent."""
        if agent_id in self._active_agents:
            del self._active_agents[agent_id]
            return True
        return False

    def get_status(self) -> dict:
        """Get deployment status."""
        type_counts = defaultdict(int)
        for agent in self._active_agents.values():
            type_counts[agent["type"]] += 1

        return {
            "active_agents": len(self._active_agents),
            "max_agents": self.policy.max_agents,
            "by_type": dict(type_counts),
            "allowed_types": self.policy.allowed_types,
            "agents": list(self._active_agents.keys())
        }


if __name__ == "__main__":
    # Demo
    policy = DeploymentPolicy(
        max_agents=5,
        max_agents_per_type={"writer": 2},
        allowed_types=["reader", "writer", "researcher", "admin"],
        require_approval_for=["admin"]
    )

    enforcer = DeploymentEnforcer(policy)

    # Deploy some agents (agent_id is now server-generated)
    print("Deploying reader:", enforcer.deploy("reader"))
    print("Deploying writer:", enforcer.deploy("writer"))
    print("Deploying writer:", enforcer.deploy("writer"))
    print("Deploying writer:", enforcer.deploy("writer"))  # Should fail (max 2)
    print("Deploying admin:", enforcer.deploy("admin"))  # Should fail (requires approval)
    print("Deploying admin with approval:", enforcer.deploy("admin", has_approval=True))  # Should succeed

    print("\nStatus:", json.dumps(enforcer.get_status(), indent=2))
