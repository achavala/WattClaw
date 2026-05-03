"""Pull a unified diff out of an LLM response.

Models are unreliable about wrapping output cleanly. We accept:
  - a fenced ```diff block
  - a fenced ```patch block
  - a bare ```...``` block whose first non-empty line starts with `diff --git`
    or `--- ` (legacy unified diff)
  - the raw text if it begins with `diff --git`

Returns the diff string or None.
"""
from __future__ import annotations

import re

_FENCED = re.compile(
    r"```(?:diff|patch)?\s*\n(?P<body>[\s\S]*?)\n```",
    re.IGNORECASE,
)


def extract_diff(text: str) -> str | None:
    if not text:
        return None
    s = text.strip()
    if s.startswith("diff --git") or s.startswith("--- "):
        return s

    for m in _FENCED.finditer(text):
        body = m.group("body").strip()
        first = body.split("\n", 1)[0].strip()
        if first.startswith("diff --git") or first.startswith("--- "):
            return body
    return None
