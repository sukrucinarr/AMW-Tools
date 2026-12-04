#!/usr/bin/env python3
"""
Integration tests for OPA agent policies.

Tests the policies by actually invoking OPA (either via subprocess or HTTP API).
Skips gracefully if OPA is not installed.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

# Path to the policy file (relative to this test file)
POLICY_FILE = Path(__file__).parent / "agent_policies.rego"


def opa_installed() -> bool:
    """Check if OPA is available on the system."""
    return shutil.which("opa") is not None


def eval_policy(input_data: dict) -> dict:
    """
    Evaluate the OPA policy with given input.

    Uses subprocess to call OPA directly (simpler than HTTP for testing).
    Returns the decision object from the policy.
    """
    result = subprocess.run(
        [
            "opa", "eval",
            "-d", str(POLICY_FILE),
            "-I",  # Read input from stdin
            "data.agent.policy.decision",
            "--format", "raw"
        ],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        timeout=10
    )

    if result.returncode != 0:
        raise RuntimeError(f"OPA eval failed: {result.stderr}")

    return json.loads(result.stdout)


@unittest.skipUnless(opa_installed(), "OPA not installed - skipping integration tests")
class TestPolicyIntegration(unittest.TestCase):
    """Integration tests for OPA agent policies."""

    def test_reader_can_read_public_file(self):
        """Reader role should be allowed to read non-sensitive files."""
        decision = eval_policy({
            "agent_role": "reader",
            "action": "read",
            "tool": "read_file",
            "resource": "/docs/readme.md"
        })

        self.assertTrue(decision["allowed"])
        self.assertFalse(decision.get("denied", False))

    def test_reader_cannot_write(self):
        """Reader role should not have write_file tool access."""
        decision = eval_policy({
            "agent_role": "reader",
            "action": "write",
            "tool": "write_file",
            "resource": "/docs/readme.md"
        })

        # Reader doesn't have write_file in their role_tools
        self.assertFalse(decision["allowed"])

    def test_writer_can_write_public_file(self):
        """Writer role should be allowed to write non-sensitive files."""
        decision = eval_policy({
            "agent_role": "writer",
            "action": "write",
            "tool": "write_file",
            "resource": "/docs/readme.md"
        })

        self.assertTrue(decision["allowed"])
        self.assertFalse(decision.get("denied", False))

    def test_sensitive_resource_requires_approval(self):
        """Accessing sensitive resources should require approval."""
        decision = eval_policy({
            "agent_role": "writer",
            "action": "read",
            "tool": "read_file",
            "resource": "/config/credentials.json"
        })

        self.assertTrue(decision["requires_approval"])

    def test_sensitive_write_denied_without_approval(self):
        """Writing to sensitive resources should be denied without approval."""
        decision = eval_policy({
            "agent_role": "writer",
            "action": "write",
            "tool": "write_file",
            "resource": "/production/config.yaml",
            "has_approval": False
        })

        self.assertTrue(decision["denied"])

    def test_sensitive_write_allowed_with_approval(self):
        """Writing to sensitive resources should work with approval."""
        decision = eval_policy({
            "agent_role": "writer",
            "action": "write",
            "tool": "write_file",
            "resource": "/production/config.yaml",
            "has_approval": True
        })

        # With approval, the deny rule doesn't trigger
        self.assertFalse(decision.get("denied", False))
        self.assertTrue(decision["requires_approval"])  # Still flagged as needing approval

    def test_unknown_role_denied(self):
        """Unknown roles should be denied."""
        decision = eval_policy({
            "agent_role": "hacker",
            "action": "read",
            "tool": "read_file",
            "resource": "/docs/readme.md"
        })

        self.assertTrue(decision["denied"])

    def test_admin_can_execute(self):
        """Admin role should have access to execute tool."""
        decision = eval_policy({
            "agent_role": "admin",
            "action": "execute",
            "tool": "execute",
            "resource": "/scripts/backup.sh"
        })

        # Admin has the tool, but execute is high-risk so requires approval
        self.assertTrue(decision["requires_approval"])

    def test_high_risk_action_requires_approval(self):
        """High-risk actions (delete, execute, etc.) require approval."""
        decision = eval_policy({
            "agent_role": "admin",
            "action": "delete",
            "tool": "delete_file",
            "resource": "/docs/old_file.txt"
        })

        self.assertTrue(decision["requires_approval"])

    def test_env_file_is_sensitive(self):
        """Files with .env should be flagged as sensitive."""
        decision = eval_policy({
            "agent_role": "reader",
            "action": "read",
            "tool": "read_file",
            "resource": "/app/.env"
        })

        self.assertTrue(decision["requires_approval"])


if __name__ == "__main__":
    # Check OPA installation and print helpful message if missing
    if not opa_installed():
        print("WARNING: OPA not installed. Skipping integration tests.")
        print("To install OPA, see README.md for instructions.")
        print()

    unittest.main(verbosity=2)
