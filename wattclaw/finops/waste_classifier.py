"""Classify waste in an imported / recorded session.

Six waste types from the brief:
  MODEL_MISROUTE       — Opus (or other frontier) used for a routine task
  FULL_REPO_SCAN       — single call's input tokens > REPO_SCAN_TOKENS threshold
  LOG_DUMP             — single call's input >> typical, signaling raw log paste
  REPEATED_FAILURE     — same task hash with retry_index ≥ 2 in same event
  TOO_VERBOSE_OUTPUT   — output_tokens > 4× the median across the event
  LONG_CONTEXT_DECAY   — event has > N calls and per-call input grows monotonically
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum

from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg


class Waste(str, Enum):
    MODEL_MISROUTE = "MODEL_MISROUTE"
    FULL_REPO_SCAN = "FULL_REPO_SCAN"
    LOG_DUMP = "LOG_DUMP"
    REPEATED_FAILURE = "REPEATED_FAILURE"
    TOO_VERBOSE_OUTPUT = "TOO_VERBOSE_OUTPUT"
    LONG_CONTEXT_DECAY = "LONG_CONTEXT_DECAY"


# Tunable thresholds. Customers can override via a future `.wattclaw/policy.yaml`.
ROUTINE_KEYWORDS = ("typo", "format", "rename", "import", "lint", "comment",
                     "docstring", "trivial", "small", "tweak")
FRONTIER_TIERS = {"frontier"}
REPO_SCAN_TOKENS = 60_000
LOG_DUMP_TOKENS = 30_000
VERBOSE_OUTPUT_RATIO = 4.0
DECAY_MIN_CALLS = 4


@dataclass
class WasteEvent:
    waste_type: Waste
    severity: str                    # 'low' | 'medium' | 'high'
    estimated_cost: float            # USD this call cost
    estimated_savings: float         # USD that would have been saved by remediation
    recommendation: str
    call_id: int | None = None
    event_id: str = ""
    detail: str = ""


def _is_routine_task(task: str) -> bool:
    t = (task or "").lower()
    return any(k in t for k in ROUTINE_KEYWORDS)


def _cheaper_alternative_cost(input_tok: int, output_tok: int) -> float:
    """Cost if Haiku had handled this call instead of a frontier model."""
    return reg.estimate_cost_usd(
        "anthropic/claude-haiku-4-5", input_tok, output_tok,
    )


def _classify_event(store: IndexStore, event_id: str) -> list[WasteEvent]:
    ev = store.get_event(event_id)
    if ev is None:
        return []
    calls = store.model_calls_for_event(event_id)
    if not calls:
        return []

    out: list[WasteEvent] = []
    task = ev["task"] or ""
    routine = _is_routine_task(task)
    output_tokens = [int(c["output_tokens"] or 0) for c in calls]
    median_out = sorted(output_tokens)[len(output_tokens) // 2] if output_tokens else 0

    for c in calls:
        in_tok = int(c["input_tokens"] or 0)
        cached = int(c["cached_input_tokens"] or 0)
        out_tok = int(c["output_tokens"] or 0)
        cost = float(c["cost_usd"] or 0)
        tier = c["tier"] or ""
        retry = int(c["retry_index"] or 0)

        # MODEL_MISROUTE: routine task on a frontier-tier model.
        if routine and tier in FRONTIER_TIERS and cost > 0:
            cheap_cost = _cheaper_alternative_cost(in_tok + cached, out_tok)
            out.append(WasteEvent(
                waste_type=Waste.MODEL_MISROUTE,
                severity="high" if cost > 1.0 else "medium",
                estimated_cost=cost,
                estimated_savings=max(0.0, cost - cheap_cost),
                recommendation=f"Route routine tasks to anthropic/claude-haiku-4-5; "
                               f"reserve frontier for hard reasoning.",
                call_id=int(c["call_id"]),
                event_id=event_id,
                detail=f"task={task!r} model={c['model']}",
            ))

        # FULL_REPO_SCAN: huge input on what's likely a small task.
        if in_tok + cached > REPO_SCAN_TOKENS:
            cheap_cost = _cheaper_alternative_cost(20_000, out_tok)
            out.append(WasteEvent(
                waste_type=Waste.FULL_REPO_SCAN,
                severity="high",
                estimated_cost=cost,
                estimated_savings=max(0.0, cost - cheap_cost),
                recommendation=(f"Use TF-IDF/dep-graph file selection; "
                                f"input was {in_tok+cached:,} tokens (~{(in_tok+cached)//4} chars)."),
                call_id=int(c["call_id"]),
                event_id=event_id,
            ))
        elif in_tok + cached > LOG_DUMP_TOKENS and out_tok < median_out:
            out.append(WasteEvent(
                waste_type=Waste.LOG_DUMP,
                severity="medium",
                estimated_cost=cost,
                estimated_savings=cost * 0.7,
                recommendation="Wrap test/log commands with `wattclaw run` to "
                               "compress before they reach context.",
                call_id=int(c["call_id"]),
                event_id=event_id,
            ))

        # REPEATED_FAILURE: retry_index ≥ 2 on same event.
        if retry >= 2 and not int(c["success"] or 0):
            out.append(WasteEvent(
                waste_type=Waste.REPEATED_FAILURE,
                severity="high",
                estimated_cost=cost,
                estimated_savings=cost,
                recommendation=("Cap retries (--max-attempts 2) and surface the "
                                "failing-test text to the next attempt as a hint."),
                call_id=int(c["call_id"]),
                event_id=event_id,
            ))

        # TOO_VERBOSE_OUTPUT: output well above median for the event.
        if median_out and out_tok > median_out * VERBOSE_OUTPUT_RATIO:
            cheap_cost = _cheaper_alternative_cost(in_tok + cached, median_out)
            out.append(WasteEvent(
                waste_type=Waste.TOO_VERBOSE_OUTPUT,
                severity="medium",
                estimated_cost=cost,
                estimated_savings=max(0.0, cost - cheap_cost),
                recommendation=("Cap completion length per task type; "
                                "ask for diff-only on routine edits."),
                call_id=int(c["call_id"]),
                event_id=event_id,
            ))

    # LONG_CONTEXT_DECAY: monotonic input growth across calls.
    if len(calls) >= DECAY_MIN_CALLS:
        inputs = [int(c["input_tokens"] or 0) + int(c["cached_input_tokens"] or 0)
                   for c in calls]
        monotonic = all(b >= a for a, b in zip(inputs, inputs[1:]))
        if monotonic and inputs[-1] > inputs[0] * 2:
            total_cost = sum(float(c["cost_usd"] or 0) for c in calls)
            out.append(WasteEvent(
                waste_type=Waste.LONG_CONTEXT_DECAY,
                severity="medium",
                estimated_cost=total_cost,
                estimated_savings=total_cost * 0.4,
                recommendation=("Insert /clear or compaction after N turns; "
                                "or close the session and start fresh once a "
                                "subtask completes."),
                event_id=event_id,
                detail=f"input grew {inputs[0]:,}→{inputs[-1]:,} over {len(calls)} calls",
            ))
    return out


def classify_repo(store: IndexStore, repo_id: int) -> list[WasteEvent]:
    """Run waste classification across all events for a repo."""
    out: list[WasteEvent] = []
    for ev in store.events_for_repo(repo_id):
        out.extend(_classify_event(store, ev["event_id"]))
    return out


def aggregate_by_type(events: list[WasteEvent]) -> dict[str, dict]:
    """Roll up waste events into a `{type: {count, cost, savings}}` summary."""
    out: dict[str, dict] = defaultdict(lambda: {"count": 0, "cost": 0.0, "savings": 0.0})
    for e in events:
        d = out[e.waste_type.value]
        d["count"] += 1
        d["cost"] += e.estimated_cost
        d["savings"] += e.estimated_savings
    return dict(out)
