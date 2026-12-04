# Agent Deployment

Controls for limiting agent deployment and implementing short-lived identity-based credentials.

**Threats addressed:** Agent Proliferation, Credential Exposure, Static Secrets

> **Starting point, not production-ready.** The deployment policy is standalone. The MCP credential example uses Aembit but the pattern works with any OAuth 2.1 provider.

---

## What This Helps Prevent

Agents can spawn other agents. Without limits, a compromised or poorly-designed agent could create unlimited child agents, consuming resources or amplifying an attack. And agents configured with static API keys carry those credentials everywhere - if one leaks, you have a long-lived secret exposed.

**Example scenario:** An attacker manipulates an agent to spawn 100 child agents, each making requests to your infrastructure. Or a single agent's API key gets logged to a debug file and is later discovered by an attacker.

Deployment controls limit agent proliferation. Short-lived credentials mean there's nothing static to steal.

---

## Files

| File | Purpose |
|------|---------|
| `deployment_policy.py` | Enforces limits on agent counts, types, and spawn rates |
| `mcp_server_example.py` | OAuth 2.1 MCP server using Aembit for short-lived tokens |

---

## Requirements

- Python 3.11+
- `fastmcp` (`pip install fastmcp`)

---

## Quick Start

```bash
# Run deployment policy demo
python deployment_policy.py

# Run MCP server in mock mode (no Aembit tenant required)
export MOCK_MODE=true
pip install fastmcp
python mcp_server_example.py
```

---

## What It Does

### Deployment Limits

Without limits, agents can spawn more agents indefinitely. The deployment policy lets you set constraints like "max 10 agents" or "admin agents require human approval."

```python
from deployment_policy import DeploymentPolicy, DeploymentEnforcer

policy = DeploymentPolicy(
    max_agents=10,
    max_agents_per_type={"writer": 3, "admin": 1},
    allowed_types=["reader", "writer", "researcher"],
    rate_limit_per_minute=5,
    require_approval_for=["admin", "deployer"]
)

enforcer = DeploymentEnforcer(policy)

# Deploy an agent - agent_id is server-generated
allowed, reason, agent_id = enforcer.deploy("writer")
if allowed:
    print(f"Deployed: {agent_id}")  # e.g., "writer-abc12345"
```

### Short-Lived Credentials

Hardcoded API keys in agent configs are a liability. If an agent gets prompt-injected, those keys are exposed. Short-lived tokens mean there's nothing static to steal - and if a token leaks, it expires quickly.

The MCP server example uses Aembit's OAuth 2.1 authorization server to issue tokens instead of static keys:

- **OAuth 2.1 + PKCE** - Standard-based auth flow
- **Short-lived tokens** - Configurable lifetime (e.g., 1 hour)
- **Zero bootstrap secrets** - No credentials stored in config

---

## Configuration

### Deployment Policy

Customize limits in your policy:

```python
policy = DeploymentPolicy(
    max_agents=20,                              # Total agent limit
    max_agents_per_type={"admin": 1},           # Per-type limits
    allowed_types=["reader", "writer"],         # Whitelist
    rate_limit_per_minute=10,                   # Spawn rate
    require_approval_for=["admin", "deployer"]  # Human approval required
)
```

### MCP Server (Aembit)

See [Aembit's MCP Auth Server Setup](https://docs.aembit.io/ai-guide/mcp/authorization-server/setup-mcp-auth-server/) for full configuration. The example file includes mock mode for demos without an Aembit tenant.

### Using Other Identity Providers

The short-lived credential pattern works with any OAuth 2.1 provider. Adapt the MCP server example for your provider:

| Provider | Token Endpoint | Notes |
|----------|----------------|-------|
| **Auth0** | `https://{tenant}.auth0.com/oauth/token` | M2M credentials, custom claims for agent identity |
| **Okta** | `https://{domain}/oauth2/default/v1/token` | Client credentials flow, groups for agent types |
| **Azure AD** | `https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token` | App registrations, managed identities for agents |
| **AWS IAM** | Use STS `AssumeRole` | Short-lived session credentials, role-based |

The key concepts are the same regardless of provider:
1. Each agent gets a unique identity (not a shared key)
2. Tokens expire quickly (minutes to hours, not days)
3. Token scope limits what the agent can access

---

## Integration

Combine deployment policy with credential provisioning:

```python
def deploy_agent(agent_type: str, has_approval: bool = False):
    allowed, reason, agent_id = enforcer.deploy(agent_type, has_approval)
    if not allowed:
        raise Exception(f"Deployment denied: {reason}")

    # agent_id is server-generated and available for identity binding
    return agent_id
```

---

## Related

- [Policy Engine](../03-policy-engine/) - Define what agents can do; this module controls how many can exist

---

## Resources

- [Aembit AI Guide](https://docs.aembit.io/ai-guide/)
- [MCP Auth Setup](https://docs.aembit.io/ai-guide/mcp/authorization-server/setup-mcp-auth-server/)
- [MCP, OAuth 2.1, PKCE, and the Future of AI Authorization](https://aembit.io/blog/mcp-oauth-2-1-pkce-and-the-future-of-ai-authorization/)
