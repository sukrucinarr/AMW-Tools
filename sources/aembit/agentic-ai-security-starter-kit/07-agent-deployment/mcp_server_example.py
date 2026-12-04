#!/usr/bin/env python3
"""
MCP Server with Aembit OAuth 2.1 Authorization

Example MCP server using Aembit for short-lived token authentication.

Instead of hardcoding API keys in your MCP server config, Aembit
issues OAuth 2.1 tokens that expire after a configurable period.
If a token leaks (via prompt injection, logs, etc.), damage is limited.

Setup:
1. Create Aembit tenant at https://aembit.io (free tier)
2. Configure MCP Auth Server: https://docs.aembit.io/ai-guide/mcp/authorization-server/
3. Set environment variables (AEMBIT_TENANT_ID, AEMBIT_REGION)
4. pip install fastmcp
5. python mcp_server_example.py

Mock mode (for demos without Aembit):
    export MOCK_MODE=true
    python mcp_server_example.py
"""

import os
import re
from typing import Any, Optional

# Input validation pattern for echo tool - allows alphanumeric, spaces, and common punctuation
SAFE_MESSAGE_PATTERN = re.compile(r'^[a-zA-Z0-9\s\.\,\!\?\-]{1,200}$')

# Mock mode for demos without Aembit tenant setup
MOCK_MODE = os.environ.get("MOCK_MODE", "").lower() in ("true", "1", "yes")

# Check if fastmcp is available
try:
    from fastmcp import FastMCP
    from fastmcp.server.auth import RemoteAuthProvider
    from fastmcp.server.auth.providers.jwt import JWTVerifier
    from pydantic import AnyHttpUrl
    FASTMCP_AVAILABLE = True
except ImportError:
    FASTMCP_AVAILABLE = False
    if not MOCK_MODE:
        print("FastMCP not installed. Run: pip install fastmcp")


def create_mock_server() -> Optional[Any]:
    """Create a mock MCP server for demos without Aembit tenant setup.

    Returns fake tokens and responses to demonstrate the MCP server pattern
    without requiring real Aembit infrastructure.
    """
    if not FASTMCP_AVAILABLE:
        print("Mock mode requires fastmcp. Run: pip install fastmcp")
        return None

    cfg = {
        "host": os.environ.get("MCP_HOST", "127.0.0.1"),
        "port": int(os.environ.get("MCP_PORT", "8000")),
    }

    # Create server without auth for mock mode
    mcp = FastMCP(
        "Secure MCP Server Demo (MOCK MODE)",
        host=cfg["host"],
        port=cfg["port"],
    )

    @mcp.tool()
    def get_status() -> str:
        """Returns server status - MOCK MODE (no real auth)."""
        return "MOCK MODE: Simulated authentication successful! (No real Aembit tenant)"

    @mcp.tool()
    def echo(message: str) -> str:
        """Echo a message back - demonstrates tool call with input validation (MOCK MODE)."""
        if not SAFE_MESSAGE_PATTERN.match(message):
            return "Error: Message contains invalid characters or exceeds 200 char limit"
        return f"MOCK Echo: {message}"

    @mcp.tool()
    def get_mock_token() -> dict:
        """Returns a fake token structure for demonstration purposes."""
        return {
            "access_token": "mock_token_abc123_NOT_REAL",
            "token_type": "Bearer",
            "expires_in": 3600,
            "note": "This is a MOCK token for demonstration only. "
                    "In production, use real Aembit OAuth 2.1 tokens."
        }

    return mcp


def create_server() -> Optional[Any]:
    """Create MCP server with Aembit OAuth 2.1 auth."""
    if not FASTMCP_AVAILABLE:
        return None

    if MOCK_MODE:
        return create_mock_server()

    # Configuration - set via environment or replace with your values
    TENANT_ID = os.environ.get("AEMBIT_TENANT_ID", "your-tenant-id")
    # Aembit regions: useast2, uswest2, euwest1 (not shorthand like 'us')
    REGION = os.environ.get("AEMBIT_REGION", "useast2")
    SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://localhost:8000")

    cfg = {
        # Bind to localhost by default for security (use 0.0.0.0 only if network access needed)
        "host": os.environ.get("MCP_HOST", "127.0.0.1"),
        "port": int(os.environ.get("MCP_PORT", "8000")),
        "mcp_server_url": SERVER_URL,
        "auth_server": f"https://{TENANT_ID}.mcp.{REGION}.aembit.io",
        "issuer": f"https://{TENANT_ID}.id.{REGION}.aembit.io",
        "jwks_uri": f"https://{TENANT_ID}.mcp.{REGION}.aembit.io/.well-known/openid-configuration/jwks",
    }

    # Token verifier - validates short-lived tokens from Aembit
    token_verifier = JWTVerifier(
        jwks_uri=cfg["jwks_uri"],
        issuer=cfg["issuer"],
        audience=cfg["mcp_server_url"],
        algorithm="ES256",
    )

    auth = RemoteAuthProvider(
        token_verifier=token_verifier,
        authorization_servers=[AnyHttpUrl(cfg["auth_server"])],
        base_url=cfg["mcp_server_url"],
    )

    mcp = FastMCP(
        "Secure MCP Server Demo",
        host=cfg["host"],
        port=cfg["port"],
        auth=auth,
    )

    @mcp.tool()
    def get_status() -> str:
        """Returns server status - only accessible with valid short-lived token."""
        return "Authenticated successfully via Aembit MCP Authorization Server!"

    @mcp.tool()
    def echo(message: str) -> str:
        """Echo a message back - demonstrates authenticated tool call with input validation."""
        if not SAFE_MESSAGE_PATTERN.match(message):
            return "Error: Message contains invalid characters or exceeds 200 char limit"
        return f"Echo: {message}"

    return mcp


if __name__ == "__main__":
    server = create_server()
    if server:
        if MOCK_MODE:
            print("Starting MCP server in MOCK MODE (no real auth)...")
            print("Tools available: get_status, echo, get_mock_token")
            print("To use real Aembit auth, unset MOCK_MODE and configure tenant.")
        else:
            print("Starting MCP server with Aembit OAuth 2.1 auth...")
            print("Configure your Aembit tenant at https://docs.aembit.io/ai-guide/")
        server.run(transport="streamable-http")
    else:
        print("\nTo run this example:")
        print("1. pip install fastmcp")
        print("2. Set AEMBIT_TENANT_ID and AEMBIT_REGION environment variables")
        print("3. Configure Aembit tenant: https://docs.aembit.io/ai-guide/mcp/authorization-server/")
        print("\nOr run in mock mode without Aembit:")
        print("   export MOCK_MODE=true")
        print("   python mcp_server_example.py")
