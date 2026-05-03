"""Context Firewall — classify tool/terminal output into exact/summarize/reference/drop.

This is the policy module behind WattClaw's "never compress decision-critical
evidence" guarantee. Used by the agent loop and the proof pack to decide what
to keep verbatim vs. summarize vs. drop entirely.

Four buckets:
  EXACT     — must be preserved verbatim (assertion lines, stack-trace root,
              file:line refs, API status codes, schema/migration deltas)
  SUMMARIZE — compress aggressively (successful test runs, install logs)
  REFERENCE — store outside context, return a pointer (long docs, packets)
  DROP      — never enter context (progress chatter, banners, "no changes")
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class Bucket(str, Enum):
    EXACT = "exact"
    SUMMARIZE = "summarize"
    REFERENCE = "reference"
    DROP = "drop"


# ---- Patterns ----

# Lines that MUST be preserved verbatim.
_EXACT_PATTERNS = [
    re.compile(r"^\s*(assert|AssertionError|FAILED|FAIL|ERROR)\b", re.IGNORECASE),
    re.compile(r"^\s*Traceback \(most recent call last\)"),
    re.compile(r"^\s*at\s+.+\(.+:\d+(:\d+)?\)$"),                 # JS stack frame
    re.compile(r"\bFile \"[^\"]+\", line \d+"),                    # Python frame
    re.compile(r"^\s*[\w./-]+:\d+:\d+\b"),                         # gcc/eslint
    re.compile(r"^\s*HTTP/[\d.]+ [45]\d{2}\b"),                    # 4xx/5xx
    re.compile(r"^\s*status(?:Code)?\s*[:=]\s*[45]\d{2}\b"),
    re.compile(r"^\s*panic:|fatal error:", re.IGNORECASE),
    re.compile(r"\b(?:CVE|GHSA)-\d{4}-\d+\b"),                     # security IDs
    re.compile(r"^\s*(ALTER|CREATE|DROP|RENAME)\s+(TABLE|INDEX|COLUMN|TYPE|SCHEMA)\b",
               re.IGNORECASE),
    re.compile(r"^\s*\+\+\+\s+|^---\s+|^@@\s+"),                   # diff headers
    re.compile(r'\bversion\s*[:=]\s*["\']?\d', re.IGNORECASE),
]

# Lines safe to drop entirely (noise).
_DROP_PATTERNS = [
    re.compile(r"^\s*\[?(INFO|DEBUG|TRACE)\]?\b", re.IGNORECASE),
    re.compile(r"^\s*Progress:\s+\d"),
    re.compile(r"^\s*\d+%\s*\|.*\|\s*\d+/\d+"),                    # tqdm bars
    re.compile(r"^\s*={5,}|^\s*-{5,}|^\s*#{5,}"),                  # banners
    re.compile(r"^\s*(?:Already up to date|Nothing to commit|"
               r"No changes|Skipping|Cached|cache hit)\b", re.IGNORECASE),
    re.compile(r"^\s*Downloading\b|^\s*Collecting\b|^\s*Requirement already satisfied"),
    re.compile(r"^\s*added \d+ packages? in \d"),                  # npm install
]

# Outputs whose entire content is fine to summarize when no EXACT line was hit.
_SUMMARIZE_HINTS = [
    re.compile(r"\bpassed\s+in\s+[\d.]+s\b"),                       # pytest summary
    re.compile(r"\bok\s*$"),                                         # cargo test
    re.compile(r"\b\d+\s+passing\b"),                                # mocha
    re.compile(r"^\s*PASS\s+", re.MULTILINE),                       # jest
]

# Outputs that should be referenced (stored outside context, pointer returned)
# rather than summarized inline. Driven by size + content type.
REFERENCE_BYTE_THRESHOLD = 8 * 1024


@dataclass
class ClassifiedLine:
    text: str
    bucket: Bucket


def classify_line(line: str) -> Bucket:
    """Single-line bucket decision. Default = SUMMARIZE."""
    if not line.strip():
        return Bucket.DROP
    for pat in _EXACT_PATTERNS:
        if pat.search(line):
            return Bucket.EXACT
    for pat in _DROP_PATTERNS:
        if pat.search(line):
            return Bucket.DROP
    return Bucket.SUMMARIZE


def classify_output(text: str, *, source: str = "tool") -> Bucket:
    """Whole-output bucket decision used by the agent before adding to context.

    REFERENCE wins when:
      - the output is large (> REFERENCE_BYTE_THRESHOLD), AND
      - it contains no EXACT lines (otherwise we keep the EXACT lines inline
        and reference the rest).
    """
    if not text:
        return Bucket.DROP
    has_exact = any(classify_line(l) == Bucket.EXACT for l in text.splitlines())
    if has_exact:
        return Bucket.EXACT
    if len(text.encode("utf-8", errors="ignore")) > REFERENCE_BYTE_THRESHOLD:
        return Bucket.REFERENCE
    if any(p.search(text) for p in _SUMMARIZE_HINTS):
        return Bucket.SUMMARIZE
    return Bucket.SUMMARIZE


def filter_text(text: str, *, max_summary_lines: int = 3) -> tuple[str, dict]:
    """Apply the policy line-by-line.

    Returns (filtered_text, stats) where stats has counts per bucket so
    WattClaw can record how much noise was dropped vs. how much evidence
    was preserved.
    """
    counts = {b.value: 0 for b in Bucket}
    kept_lines: list[str] = []
    pending_summary: list[str] = []

    def _flush_summary() -> None:
        if not pending_summary:
            return
        if len(pending_summary) <= max_summary_lines:
            kept_lines.extend(pending_summary)
        else:
            head = pending_summary[:max_summary_lines]
            kept_lines.extend(head)
            kept_lines.append(
                f"  […{len(pending_summary) - max_summary_lines} more lines summarized…]"
            )
        pending_summary.clear()

    for line in text.splitlines():
        b = classify_line(line)
        counts[b.value] += 1
        if b == Bucket.EXACT:
            _flush_summary()
            kept_lines.append(line)
        elif b == Bucket.DROP:
            continue
        else:                       # SUMMARIZE
            pending_summary.append(line)
    _flush_summary()

    return "\n".join(kept_lines), counts


def bytes_saved(original: str, filtered: str) -> int:
    return max(0, len(original.encode("utf-8")) - len(filtered.encode("utf-8")))
