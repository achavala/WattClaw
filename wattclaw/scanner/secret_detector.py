"""Identify files that likely contain secrets or sensitive config."""
from __future__ import annotations

import re
from pathlib import Path

SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", ".env.development",
    "secrets.yaml", "secrets.yml", "secrets.json",
    "credentials", "credentials.json", "credentials.yaml",
    "id_rsa", "id_ed25519", ".pem",
    "service-account.json", "gcp-key.json",
    ".pypirc", ".npmrc",
}

SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore")

SECRET_PATTERN = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|aws_access|aws_secret|"
    r"client_secret|private_key)\s*[:=]\s*['\"]?[A-Za-z0-9/_+\-]{12,}",
    re.IGNORECASE,
)


def is_sensitive_path(path: str | Path) -> bool:
    p = Path(path)
    name = p.name.lower()
    if name in {n.lower() for n in SENSITIVE_NAMES}:
        return True
    if any(name.endswith(s) for s in SENSITIVE_SUFFIXES):
        return True
    if name.startswith(".env"):
        return True
    return False


def file_has_secret_marker(path: str | Path, max_bytes: int = 64_000) -> bool:
    """Cheap content sniff: read up to max_bytes and search for typical patterns."""
    try:
        data = Path(path).read_bytes()[:max_bytes]
        text = data.decode("utf-8", errors="ignore")
    except OSError:
        return False
    return bool(SECRET_PATTERN.search(text))
