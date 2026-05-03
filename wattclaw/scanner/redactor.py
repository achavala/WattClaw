"""Inline secret redaction for context packets.

Designed to be conservative: false negatives are worse than false positives, so
we err toward redacting anything that smells like a key/token/password. Returns
the redacted text plus a count of replacements so we can record it in the
exposure ledger as `secrets_redacted`.
"""
from __future__ import annotations

import re

# (name, pattern, replacement)
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    # AWS access keys
    ("aws_access_key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
     "[REDACTED_AWS_KEY]"),
    # GitHub tokens
    ("github_token",
     re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b"),
     "[REDACTED_GITHUB_TOKEN]"),
    # Slack tokens
    ("slack_token",
     re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
     "[REDACTED_SLACK_TOKEN]"),
    # Anthropic / OpenAI-style API keys
    ("anthropic_key",
     re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
     "[REDACTED_ANTHROPIC_KEY]"),
    ("openai_key",
     re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
     "[REDACTED_OPENAI_KEY]"),
    # PEM/RSA private keys (multi-line)
    ("private_key",
     re.compile(
         r"-----BEGIN (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----"
         r"[\s\S]*?-----END (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----"
     ),
     "[REDACTED_PRIVATE_KEY_BLOCK]"),
    # Generic key=value: api_key="..." / TOKEN: "..."
    # The captured high-entropy value gets redacted while keeping the assignment.
    ("kv_assignment",
     re.compile(
         r"(?P<lhs>(?:api[_-]?key|secret|token|passwd|password|client_secret|private_key|access_key)"
         r"\s*[:=]\s*['\"]?)"
         r"(?P<val>[A-Za-z0-9/_+\-]{12,})"
         r"(?P<rhs>['\"]?)",
         re.IGNORECASE,
     ),
     None),  # callable replacement below
]


def _kv_replace(m: "re.Match[str]") -> str:
    return f"{m.group('lhs')}[REDACTED]{m.group('rhs')}"


def redact(text: str) -> tuple[str, int]:
    """Return (redacted_text, count_of_replacements)."""
    count = 0
    for name, pat, repl in _PATTERNS:
        if name == "kv_assignment":
            text, n = pat.subn(_kv_replace, text)
        else:
            text, n = pat.subn(repl or "[REDACTED]", text)
        count += n
    return text, count
