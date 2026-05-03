"""Model-routing policy file (`.wattclaw/policy.yaml` or built-in default).

Lets a team express:
  - per-task-type model + budget
  - frontier-model approval gates
  - per-call max input/output tokens

Loaded by `wattclaw run`-style commands and the agent loop. Falls back to
the built-in DEFAULT_POLICY when no file exists.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None


@dataclass
class TaskPolicy:
    """One policy bucket — applies when any of `match_keywords` is in the task."""
    name: str
    match_keywords: tuple[str, ...]
    model: str
    fallback: str | None = None
    max_cost_per_task: float = 5.0
    max_input_tokens: int = 60_000
    max_output_tokens: int = 4_000
    opus_allowed: bool = True
    opus_after_failed_attempts: int | None = None


@dataclass
class Policy:
    default: TaskPolicy
    buckets: list[TaskPolicy] = field(default_factory=list)

    def for_task(self, task: str) -> TaskPolicy:
        t = (task or "").lower()
        for b in self.buckets:
            if any(kw in t for kw in b.match_keywords):
                return b
        return self.default


DEFAULT_POLICY = Policy(
    default=TaskPolicy(
        name="default",
        match_keywords=(),
        model="anthropic/claude-haiku-4-5",
        fallback="anthropic/claude-sonnet-4-6",
        max_cost_per_task=2.00,
        opus_allowed=False,
    ),
    buckets=[
        TaskPolicy(
            name="small_bug_fix",
            match_keywords=("typo", "small bug", "fix lint", "format", "rename"),
            model="anthropic/claude-haiku-4-5",
            fallback="anthropic/claude-sonnet-4-6",
            max_cost_per_task=0.50,
            opus_allowed=False,
        ),
        TaskPolicy(
            name="test_failure",
            match_keywords=("failing test", "test fails", "test failure",
                            "pytest", "jest"),
            model="anthropic/claude-sonnet-4-6",
            fallback="anthropic/claude-opus-4-7",
            opus_after_failed_attempts=2,
        ),
        TaskPolicy(
            name="architecture",
            match_keywords=("architecture", "design", "refactor entire",
                            "schema migration", "redesign"),
            model="anthropic/claude-opus-4-7",
            max_input_tokens=25_000,
            max_cost_per_task=10.00,
        ),
        TaskPolicy(
            name="final_review",
            match_keywords=("final review", "pr review", "code review"),
            model="anthropic/claude-opus-4-7",
            max_cost_per_task=2.00,
            max_input_tokens=15_000,
        ),
        TaskPolicy(
            name="production_incident",
            match_keywords=("production", "incident", "outage", "p0", "p1"),
            model="anthropic/claude-sonnet-4-6",
            fallback="anthropic/claude-opus-4-7",
            max_cost_per_task=20.00,
        ),
    ],
)


def _to_task_policy(name: str, raw: dict) -> TaskPolicy:
    return TaskPolicy(
        name=name,
        match_keywords=tuple(raw.get("match_keywords", [])),
        model=raw.get("model", "anthropic/claude-haiku-4-5"),
        fallback=raw.get("fallback"),
        max_cost_per_task=float(raw.get("max_cost_per_task", 2.0)),
        max_input_tokens=int(raw.get("max_input_tokens", 60_000)),
        max_output_tokens=int(raw.get("max_output_tokens", 4_000)),
        opus_allowed=bool(raw.get("opus_allowed", True)),
        opus_after_failed_attempts=raw.get("opus_after_failed_attempts"),
    )


def load_policy(repo_root: str | Path) -> Policy:
    """Load `<repo>/.wattclaw/policy.yaml` if present; else DEFAULT_POLICY."""
    p = Path(repo_root) / ".wattclaw" / "policy.yaml"
    if not p.exists() or yaml is None:
        return DEFAULT_POLICY
    try:
        data = yaml.safe_load(p.read_text()) or {}
    except Exception:
        return DEFAULT_POLICY
    mp = data.get("model_policy") or {}
    if not mp:
        return DEFAULT_POLICY
    default_raw = mp.get("default", {})
    default = _to_task_policy("default", default_raw) if default_raw else DEFAULT_POLICY.default
    buckets = [
        _to_task_policy(name, raw) for name, raw in mp.items()
        if name != "default" and isinstance(raw, dict)
    ]
    return Policy(default=default, buckets=buckets)
