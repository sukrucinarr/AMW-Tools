# Security

HopBot runs shell commands, edits files and can control a screen for you, so we
take security reports seriously.

## Reporting a vulnerability

Please **don't open a public issue.** Use your repository host's private
vulnerability reporting (on GitHub: the repository's **Security** tab → **Report a
vulnerability**). Include what you found, how to reproduce it, and what an
attacker could do with it. You'll get a reply within a few days.

## In scope

- Ways for a web page, document, email or connected app to make an agent act
  without the user's approval where an approval should apply
- Escaping the renderer sandbox, the preload bridge or the method allowlist
- Reading API keys, access tokens or SSH keys from outside their stores
- hopbot-server: authentication, pairing, tickets for the screen viewer, routine
  webhooks
- Path confinement of the file and memory tools

## Out of scope

- Agents doing what their approval settings allow. On a server, nothing asks by
  default; that is a setting, not a vulnerability.
- Problems in a model provider's service, or in a third-party MCP server you
  connected.
