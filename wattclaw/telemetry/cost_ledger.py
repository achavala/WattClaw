"""Record per-task cost + savings into the SQLite ledger."""
from __future__ import annotations

from dataclasses import dataclass

from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg


# The "naive baseline" assumes the user dumped the whole repo into a frontier model.
BASELINE_MODEL_KEY = "anthropic/claude-opus-4-7"


@dataclass
class LedgerEntry:
    repo_id: int | None
    task: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    baseline_tokens: int
    files_used: int
    files_total: int
    tests_passed: int | None = None
    tests_total: int | None = None
    success: bool = False
    notes: str = ""

    @property
    def cost_usd(self) -> float:
        # provider_registry uses keys like "<provider>/<model_short>" but we
        # store free-form provider/model in the ledger; reconstruct the key.
        key = f"{self.provider}/{self.model}"
        if key in reg.MODELS:
            return reg.estimate_cost_usd(key, self.prompt_tokens, self.completion_tokens)
        # Fallback: zero (e.g. local) when key unknown.
        return 0.0

    @property
    def baseline_cost_usd(self) -> float:
        # If we'd dumped the whole repo into a frontier model with the same
        # expected completion length, this is what it would have cost.
        return reg.estimate_cost_usd(
            BASELINE_MODEL_KEY, self.baseline_tokens, self.completion_tokens
        )

    def as_row(self) -> dict[str, object]:
        return {
            "repo_id": self.repo_id,
            "task": self.task,
            "provider": self.provider,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_usd": self.cost_usd,
            "baseline_tokens": self.baseline_tokens,
            "baseline_cost_usd": self.baseline_cost_usd,
            "files_used": self.files_used,
            "files_total": self.files_total,
            "tests_passed": self.tests_passed,
            "tests_total": self.tests_total,
            "success": int(self.success),
            "notes": self.notes,
        }


def record(store: IndexStore, entry: LedgerEntry) -> int:
    return store.record_ledger(entry.as_row())
