#!/usr/bin/env python3
"""Test pre_tool_call.py blocking patterns"""
import json
import subprocess
import sys

# Test variable expansion blocking - this is key for shell escape attacks
test_cases = [
    # Command substitution patterns that should be blocked
    ('$(whoami)', 'command_substitution', True),
    ('`id`', 'command_substitution', True),
    ('${HOME}', 'command_substitution', True),
    ('$PATH', 'command_substitution', True),
    ('ls -la', 'safe', False),
]

results = []
for cmd, expected_tier, should_block in test_cases:
    input_json = json.dumps({'tool': 'bash', 'input': {'command': cmd}})
    result = subprocess.run([sys.executable, 'pre_tool_call.py'], input=input_json, capture_output=True, text=True)
    is_blocked = result.returncode == 2
    passed = is_blocked == should_block
    status = 'PASS' if passed else 'FAIL'
    results.append((status, expected_tier, cmd[:30], is_blocked))

for status, tier, cmd, blocked in results:
    print(f'{status}: {tier:20} {cmd:30} blocked={blocked}')
