#!/usr/bin/env python3
"""
hook_example.py - PreToolUse hook that wraps Bash commands with Bubblewrap

This demonstrates how to integrate Bubblewrap sandboxing with AI coding assistants
like Claude Code. The hook intercepts Bash tool calls and wraps them with bwrap
for network isolation.

Usage:
    Register in ~/.claude/settings.json:
    {
        "hooks": {
            "PreToolUse": [{
                "matcher": "Bash",
                "hooks": [{"type": "command", "command": "python3 hook_example.py"}]
            }]
        }
    }

    Activate sandbox mode:
    touch ~/.sandbox-active

    Deactivate:
    rm ~/.sandbox-active
"""

import json
import sys
import shlex
import os


def wrap_with_bubblewrap(command: str, cwd: str) -> str:
    """
    Wrap command with bubblewrap for network isolation.

    Uses --unshare-all for full namespace isolation including network.
    Modern Linux compatibility: uses symlinks for /bin, /lib, /lib64.
    """
    args = [
        'bwrap',
        '--unshare-all',
        '--die-with-parent',
        '--cap-drop', 'ALL',
        # System paths (read-only)
        '--ro-bind', '/usr', '/usr',
        '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib',
        '--symlink', 'usr/lib64', '/lib64',
        # Config files (optional, for DNS resolution attempts)
        '--ro-bind-try', '/etc/resolv.conf', '/etc/resolv.conf',
        '--ro-bind-try', '/etc/hosts', '/etc/hosts',
        '--ro-bind-try', '/etc/passwd', '/etc/passwd',
        '--ro-bind-try', '/etc/group', '/etc/group',
        '--ro-bind-try', '/etc/ssl', '/etc/ssl',
        '--ro-bind-try', '/etc/ca-certificates', '/etc/ca-certificates',
        # Required virtual filesystems
        '--proc', '/proc',
        '--dev', '/dev',
        # Writable temp
        '--tmpfs', '/tmp',
        # Project directory (read-only)
        '--ro-bind', cwd, '/workspace',
        '--chdir', '/workspace',
        # Command to run
        '--', '/bin/sh', '-c', command
    ]
    return ' '.join(shlex.quote(arg) for arg in args)


def main():
    """
    PreToolUse hook entry point.

    Reads hook data from stdin, optionally wraps Bash commands with bwrap,
    and outputs JSON response to stdout.
    """
    try:
        # Read hook input from stdin
        hook_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        # Invalid input - allow through
        sys.exit(0)

    tool_name = hook_data.get('tool_name')
    tool_input = hook_data.get('tool_input', {})

    # Only wrap Bash commands when sandbox marker exists
    sandbox_marker = os.path.expanduser('~/.sandbox-active')

    if tool_name == 'Bash' and os.path.exists(sandbox_marker):
        command = tool_input.get('command', '')

        if command:
            cwd = os.getcwd()
            wrapped = wrap_with_bubblewrap(command, cwd)

            # CRITICAL: Include ALL original tool_input fields
            # Claude Code ignores updatedInput if fields are missing (Issue #11113)
            response = {
                'hookSpecificOutput': {
                    'hookEventName': 'PreToolUse',
                    'permissionDecision': 'allow',
                    'updatedInput': {**tool_input, 'command': wrapped}
                }
            }

            print(json.dumps(response))
            sys.exit(0)

    # Allow other tools/commands through unchanged
    sys.exit(0)


if __name__ == '__main__':
    main()
