"""Layer 3 — Intent Classifier.

Classifies a free-text task description into one of seven intents from the
brief and emits a recommended (model_tier, max_input_tokens, run_tools) tuple.
Pure pattern-matching for now (deterministic + fast); a real customer pilot
can swap in a small classifier model later — the function signature stays the same.

Intents:
  EXPLAIN          — small model, narrow context
  RENAME           — deterministic tool, no frontier model
  GENERATE_TESTS   — medium model, test-graph context
  FIX_BUG          — strong model, logs + related files
  ARCHITECTURE     — strongest model, repo map + docs
  SECURITY_REVIEW  — strong model + SAST + dep scan
  REFACTOR         — staged plan + cheap planning + expensive final review
  UNKNOWN          — fallback (medium model, default context)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    EXPLAIN = "EXPLAIN"
    RENAME = "RENAME"
    GENERATE_TESTS = "GENERATE_TESTS"
    FIX_BUG = "FIX_BUG"
    ARCHITECTURE = "ARCHITECTURE"
    SECURITY_REVIEW = "SECURITY_REVIEW"
    REFACTOR = "REFACTOR"
    UNKNOWN = "UNKNOWN"


# (intent, regex pattern, base confidence)
_RULES: list[tuple[Intent, re.Pattern[str], float]] = [
    (Intent.EXPLAIN,
     re.compile(r"\b(explain|describe|what does|how does|walk me through|"
                r"summari[sz]e)\b", re.IGNORECASE), 0.85),
    (Intent.RENAME,
     re.compile(r"\b(rename|renaming|rename(?:s)? to|change name of)\b",
                re.IGNORECASE), 0.95),
    (Intent.GENERATE_TESTS,
     re.compile(r"\b(generate|write|add)\s+tests?\b|\bunit tests?\b|"
                r"\btest coverage\b", re.IGNORECASE), 0.85),
    (Intent.FIX_BUG,
     re.compile(r"\b(fix|debug|broken|bug|failure|fails?|crash|error|"
                r"production incident|outage|p[01]\b)", re.IGNORECASE), 0.80),
    (Intent.ARCHITECTURE,
     re.compile(r"\b(architecture|redesign|service boundaries?|domain model|"
                r"event source|microservice|monolith)\b", re.IGNORECASE), 0.90),
    (Intent.SECURITY_REVIEW,
     re.compile(r"\b(security|vulnerability|CVE|GHSA|threat model|SAST|DAST|"
                r"dependency audit|injection|XSS|SSRF)\b", re.IGNORECASE), 0.90),
    (Intent.REFACTOR,
     re.compile(r"\b(refactor|extract method|extract function|move to|"
                r"clean ?up|simplif(?:y|ication))\b", re.IGNORECASE), 0.80),
]


@dataclass
class IntentResult:
    intent: Intent
    confidence: float
    matched_pattern: str
    recommended_tier: str         # 'local' | 'cheap' | 'mid' | 'frontier'
    max_input_tokens: int
    suggested_tools: tuple[str, ...]    # e.g. ('ripgrep', 'semgrep')
    notes: str


def _recommendation(intent: Intent) -> tuple[str, int, tuple[str, ...], str]:
    """Returns (tier, max_input_tokens, tools, notes) for an intent."""
    table = {
        Intent.EXPLAIN:         ("cheap",    8_000,  ("ripgrep",),
                                  "Small narrow context — no frontier needed."),
        Intent.RENAME:          ("local",    4_000,  ("ripgrep", "ast-rename"),
                                  "Use a deterministic refactor tool; LLM not required."),
        Intent.GENERATE_TESTS:  ("mid",      30_000, ("test-graph",),
                                  "Mid-tier with test-map context."),
        Intent.FIX_BUG:         ("mid",      40_000, ("ripgrep", "stack-trace-parser"),
                                  "Mid-tier; escalate to frontier on test failure."),
        Intent.ARCHITECTURE:    ("frontier", 25_000, ("repo-map", "docs",),
                                  "Frontier model, capped context (≤25k)."),
        Intent.SECURITY_REVIEW: ("mid",      20_000, ("semgrep", "bandit", "osv-scanner"),
                                  "Mid + SAST + dependency scan; preserve EXACT findings."),
        Intent.REFACTOR:        ("mid",      40_000, ("ripgrep", "test-graph"),
                                  "Cheap plan + frontier final review pattern."),
        Intent.UNKNOWN:         ("mid",      30_000, (),
                                  "No intent match; default to mid-tier."),
    }
    return table[intent]


def classify(task: str) -> IntentResult:
    """Classify a single task description. Always returns a result (UNKNOWN if nothing matches)."""
    if not task or not task.strip():
        tier, mit, tools, notes = _recommendation(Intent.UNKNOWN)
        return IntentResult(Intent.UNKNOWN, 0.0, "", tier, mit, tools, notes)

    matches: list[tuple[Intent, float, str]] = []
    for intent, pat, base in _RULES:
        m = pat.search(task)
        if m:
            # Bump confidence slightly when multiple words from the pattern hit.
            hits = len(pat.findall(task))
            conf = min(0.99, base + 0.04 * max(0, hits - 1))
            matches.append((intent, conf, m.group(0)))

    if not matches:
        tier, mit, tools, notes = _recommendation(Intent.UNKNOWN)
        return IntentResult(Intent.UNKNOWN, 0.0, "", tier, mit, tools, notes)

    # On overlap, security/architecture/fix_bug win over softer intents
    # because acting on the wrong recommendation is more costly there.
    priority = (Intent.SECURITY_REVIEW, Intent.ARCHITECTURE, Intent.FIX_BUG,
                 Intent.REFACTOR, Intent.GENERATE_TESTS, Intent.RENAME, Intent.EXPLAIN)
    matches.sort(key=lambda m: (priority.index(m[0]), -m[1]))
    intent, conf, hit = matches[0]
    tier, mit, tools, notes = _recommendation(intent)
    return IntentResult(intent, conf, hit, tier, mit, tools, notes)
