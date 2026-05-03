"""Lever 7 — Budget-aware agent mode.

Estimate the cost of a task before running, then apply soft + hard caps:
  - estimated_cost ≤ soft_cap            → 'allow'
  - soft_cap < estimated_cost ≤ hard_cap → 'warn' (proceed but emit a warning)
  - estimated_cost > hard_cap            → 'require_approval' or 'block'

Records every decision into `budget_decisions` so a CFO/admin sees an audit
trail of which expensive tasks were approved by whom.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Decision(str, Enum):
    ALLOW = "allow"
    WARN = "warn"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


# Defaults from the brief's Lever 7 table.
DEFAULT_SOFT_CAP = 1.00
DEFAULT_HARD_CAP = 10.00
DEFAULT_BLOCK_CAP = 100.00


@dataclass
class BudgetDecision:
    decision: Decision
    estimated_cost_usd: float
    cap_usd: float                # the cap that triggered this decision
    rationale: str


def estimate_cost(model_key: str, prompt_tokens: int,
                   expected_completion_tokens: int = 1500,
                   cached_input_tokens: int = 0) -> float:
    fresh = max(0, prompt_tokens - cached_input_tokens)
    return reg.estimate_cost_usd(
        model_key, fresh, expected_completion_tokens,
        cached_input_tokens=cached_input_tokens,
    )


def evaluate(estimated_cost_usd: float,
              *,
              soft_cap_usd: float = DEFAULT_SOFT_CAP,
              hard_cap_usd: float = DEFAULT_HARD_CAP,
              block_cap_usd: float = DEFAULT_BLOCK_CAP,
              auto_approve: bool = False) -> BudgetDecision:
    """Apply caps in increasing order. `auto_approve` skips the approval gate
    (useful for CI pipelines that have a separate approval workflow)."""
    if estimated_cost_usd <= soft_cap_usd:
        return BudgetDecision(
            Decision.ALLOW, estimated_cost_usd, soft_cap_usd,
            f"under soft cap ${soft_cap_usd:.2f}",
        )
    if estimated_cost_usd <= hard_cap_usd:
        return BudgetDecision(
            Decision.WARN, estimated_cost_usd, hard_cap_usd,
            f"between soft (${soft_cap_usd:.2f}) and hard (${hard_cap_usd:.2f}) caps; proceeding with warning",
        )
    if estimated_cost_usd <= block_cap_usd:
        decision = Decision.ALLOW if auto_approve else Decision.REQUIRE_APPROVAL
        return BudgetDecision(
            decision, estimated_cost_usd, block_cap_usd,
            ("auto-approved (CI mode)" if auto_approve
             else f"requires explicit approval (between hard ${hard_cap_usd:.2f} "
                  f"and block ${block_cap_usd:.2f} caps)"),
        )
    return BudgetDecision(
        Decision.BLOCK, estimated_cost_usd, block_cap_usd,
        f"over block cap ${block_cap_usd:.2f}; refuse to run",
    )


def record(store: IndexStore, repo_id: int, task: str,
            decision: BudgetDecision, *, approved_by: str | None = None,
            notes: str = "") -> int:
    return store.insert_budget_decision({
        "ts": _now_iso(),
        "repo_id": repo_id,
        "task": task,
        "estimated_cost_usd": decision.estimated_cost_usd,
        "cap_usd": decision.cap_usd,
        "decision": decision.decision.value,
        "approved_by": approved_by,
        "notes": notes or decision.rationale,
    })
