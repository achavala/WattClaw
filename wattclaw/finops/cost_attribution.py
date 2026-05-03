"""Cost-per-PR / Cost-per-issue attribution.

Aggregates `model_calls` cost across events tagged with a given PR number or
Jira/GitHub issue key. Returns the dollar AND token totals plus the "accepted"
fraction (events linked to merges in `quality_history`).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..index.sqlite_store import IndexStore
from ..telemetry.cost_calculator import cost_for_event, token_totals_for_event


@dataclass
class GroupCost:
    key: str                          # PR number as str, or issue key
    events: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    failed_cost_usd: float
    accepted: bool                    # was at least one event linked to a merge?


def _accepted(store: IndexStore, repo_id: int, event_ids: list[str]) -> bool:
    if not event_ids:
        return False
    rows = store.quality_history_for(repo_id, kind="merge")
    merged_event_ids = {r["event_id"] for r in rows if r["event_id"]}
    return any(eid in merged_event_ids for eid in event_ids)


def cost_per_pr(store: IndexStore, repo_id: int) -> list[GroupCost]:
    out: list[GroupCost] = []
    for pr, evs in store.events_by_pr(repo_id).items():
        eids = [e["event_id"] for e in evs]
        toks = sum_in = sum_out = 0; cost = failed = 0.0
        for eid in eids:
            t = token_totals_for_event(store, eid)
            c = cost_for_event(store, eid)
            sum_in += t["input_tokens"] + t["cached_input_tokens"]
            sum_out += t["output_tokens"]
            cost += c.total_cost_usd
            failed += c.failed_cost_usd
        out.append(GroupCost(
            key=f"#{pr}", events=len(eids),
            input_tokens=sum_in, output_tokens=sum_out,
            cost_usd=cost, failed_cost_usd=failed,
            accepted=_accepted(store, repo_id, eids),
        ))
    out.sort(key=lambda g: -g.cost_usd)
    return out


def cost_per_issue(store: IndexStore, repo_id: int) -> list[GroupCost]:
    out: list[GroupCost] = []
    for issue, evs in store.events_by_issue(repo_id).items():
        eids = [e["event_id"] for e in evs]
        sum_in = sum_out = 0; cost = failed = 0.0
        for eid in eids:
            t = token_totals_for_event(store, eid)
            c = cost_for_event(store, eid)
            sum_in += t["input_tokens"] + t["cached_input_tokens"]
            sum_out += t["output_tokens"]
            cost += c.total_cost_usd
            failed += c.failed_cost_usd
        out.append(GroupCost(
            key=issue, events=len(eids),
            input_tokens=sum_in, output_tokens=sum_out,
            cost_usd=cost, failed_cost_usd=failed,
            accepted=_accepted(store, repo_id, eids),
        ))
    out.sort(key=lambda g: -g.cost_usd)
    return out


def cost_per_accepted_pr(groups: list[GroupCost]) -> tuple[int, float, float]:
    """Returns (accepted_count, total_cost_on_accepted, cost_per_accepted)."""
    accepted = [g for g in groups if g.accepted]
    if not accepted:
        return 0, 0.0, 0.0
    total = sum(g.cost_usd for g in accepted)
    return len(accepted), total, total / len(accepted)
