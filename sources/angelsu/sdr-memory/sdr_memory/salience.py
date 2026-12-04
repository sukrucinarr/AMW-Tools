"""Salience filter — decides whether a piece of text is worth storing.

Rejects procedural narration ("let me search...", "starting analysis...") and
short chatter. Accepts high-signal operational text (errors, incidents,
resolutions) and medium-length declarative facts.

Examples of accepted text:
    - "database connection pool exhausted after timeout"
    - "payment gateway returned error 503 during billing cycle"
    - "resolved: root cause was auth token expiry on the API server"

Examples of rejected text:
    - "let me check that for you"
    - "/home/user/some/path"
    - "ok"
"""

from __future__ import annotations

import re

REJECT_PATTERNS = [
    re.compile(r"^\s*(i('| a)?ll|i will|let me|now i('| a)?ll|voy a|ahora voy)\b", re.IGNORECASE),
    re.compile(r"^\s*(starting|iniciando)\b", re.IGNORECASE),
    re.compile(r"^\s*(searching|buscando|reading|leyendo)\b", re.IGNORECASE),
]

PATH_ONLY_RE = re.compile(r"^\s*([/~]?[A-Za-z0-9._/\-]+)\s*$")

HIGH_SIGNAL_RE = re.compile(
    r"\b("
    r"srv-|sql|db|timeout|oom|error|failed|critical|root cause|resolved|fixed|restart|"
    r"billing|payment|gateway|ticket|alert|sev[0-9]"
    r")\b",
    re.IGNORECASE,
)


def is_salient(text: str) -> tuple[bool, str]:
    """Determine whether ``text`` is worth persisting to long-term memory.

    Returns ``(keep, reason)`` where *keep* is a bool and *reason* is a
    short tag explaining the decision.

    Possible reasons:
        - ``too_short``: text is shorter than 8 characters
        - ``procedural_narration``: matches a reject pattern
        - ``path_only``: text is just a file path
        - ``high_signal_keyword``: contains an operationally important keyword
        - ``length_fallback``: text is >= 60 chars (likely a declarative fact)
        - ``low_information``: none of the above matched
    """
    if not text or len(text) < 8:
        return False, "too_short"
    for p in REJECT_PATTERNS:
        if p.search(text):
            return False, "procedural_narration"
    if PATH_ONLY_RE.fullmatch(text):
        return False, "path_only"
    if HIGH_SIGNAL_RE.search(text):
        return True, "high_signal_keyword"
    # Fallback: keep medium-length declarative facts; reject short chatter.
    if len(text) >= 60:
        return True, "length_fallback"
    return False, "low_information"
