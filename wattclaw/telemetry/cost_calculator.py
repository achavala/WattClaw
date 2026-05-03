"""Aggregate model_calls into cost KPIs for an event or a set of events."""
from __future__ import annotations

from dataclasses import dataclass

from ..index.sqlite_store import IndexStore


@dataclass
class CostBreakdown:
    total_cost_usd: float
    successful_cost_usd: float
    failed_cost_usd: float
    by_tier: dict[str, float]
    by_model: dict[str, float]
    call_count: int
    successful_calls: int

    @property
    def failed_spend_ratio(self) -> float:
        return (self.failed_cost_usd / self.total_cost_usd) if self.total_cost_usd else 0.0


def cost_for_event(store: IndexStore, event_id: str) -> CostBreakdown:
    rows = store.model_calls_for_event(event_id)
    total = succ_cost = fail_cost = 0.0
    by_tier: dict[str, float] = {}
    by_model: dict[str, float] = {}
    succ_calls = 0
    for r in rows:
        c = float(r["cost_usd"] or 0)
        total += c
        if int(r["success"] or 0):
            succ_cost += c
            succ_calls += 1
        else:
            fail_cost += c
        tier = (r["tier"] or "unknown")
        by_tier[tier] = by_tier.get(tier, 0.0) + c
        key = f"{r['provider']}/{r['model']}"
        by_model[key] = by_model.get(key, 0.0) + c

    return CostBreakdown(
        total_cost_usd=total,
        successful_cost_usd=succ_cost,
        failed_cost_usd=fail_cost,
        by_tier=by_tier,
        by_model=by_model,
        call_count=len(rows),
        successful_calls=succ_calls,
    )


def token_totals_for_event(store: IndexStore, event_id: str) -> dict[str, int]:
    rows = store.model_calls_for_event(event_id)
    inp = sum(int(r["input_tokens"] or 0) for r in rows)
    cached = sum(int(r["cached_input_tokens"] or 0) for r in rows)
    out = sum(int(r["output_tokens"] or 0) for r in rows)
    return {
        "input_tokens": inp,
        "cached_input_tokens": cached,
        "output_tokens": out,
        "total_tokens": inp + cached + out,
    }
