# OPA Policy for Agentic AI Actions
# OWASP Threats: T2 (Tool Misuse), T3 (Privilege Compromise),
#                T6 (Goal Manipulation), T9 (Identity Spoofing)

package agent.policy

import rego.v1

default allow := false
default require_approval := false
default deny := false

# Role-based tool permissions
role_tools := {
    "reader": ["read_file", "search", "list_files", "grep"],
    "writer": ["read_file", "search", "list_files", "grep", "write_file", "edit_file"],
    "admin": ["read_file", "search", "list_files", "grep", "write_file", "edit_file", "delete_file", "execute", "bash"]
}

# High-risk actions requiring approval
high_risk_actions := {"delete", "execute", "deploy", "modify_permissions", "bash"}

# Sensitive resource patterns
sensitive_patterns := ["production", "credentials", "pii", "secrets", "admin", ".env"]

# Allow if role has permission for tool and not sensitive
allow if {
    input.tool in role_tools[input.agent_role]
    not is_high_risk
    not is_sensitive_resource
}

# Allow read-only on non-sensitive resources (only for valid roles)
allow if {
    input.agent_role in object.keys(role_tools)
    input.action == "read"
    not is_sensitive_resource
}

# Require approval for high-risk actions
require_approval if {
    is_high_risk
}

# Require approval for sensitive resources
require_approval if {
    is_sensitive_resource
}

# Helper: check if action is high-risk
is_high_risk if {
    input.action in high_risk_actions
}

is_high_risk if {
    input.tool in high_risk_actions
}

# Helper: check if resource is sensitive
is_sensitive_resource if {
    some pattern in sensitive_patterns
    contains(lower(input.resource), pattern)
}

# Explicit denials (override allow)
deny if {
    is_sensitive_resource
    input.action in {"write", "delete", "modify"}
    not input.has_approval
}

deny if {
    not input.agent_role in object.keys(role_tools)
}

# Deny if role doesn't have permission for the tool (approval doesn't bypass role restrictions)
deny if {
    input.agent_role in object.keys(role_tools)
    not input.tool in role_tools[input.agent_role]
}

# Final decision output
decision := {
    "allowed": allow,
    "denied": deny,
    "requires_approval": require_approval,
    "has_approval": object.get(input, "has_approval", false),
    "reason": reason
}

reason := "Allowed: role has permission" if {
    allow
    not deny
    not require_approval
}

reason := "Approved: human approval granted" if {
    require_approval
    not deny
    input.has_approval
}

reason := "Requires human approval" if {
    require_approval
    not deny
    not input.has_approval
}

reason := "Denied: policy violation" if {
    deny
}

reason := "Denied: no matching allow rule" if {
    not allow
    not deny
    not require_approval
}
