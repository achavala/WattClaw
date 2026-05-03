"""Record every model call (provider, tokens, latency, cost, retry) for an event."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16] if s else ""


@dataclass
class ModelCall:
    event_id: str
    provider: str
    model: str
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0
    latency_ms: int = 0
    retry_index: int = 0
    success: bool = True
    prompt: str = ""
    response: str = ""
    is_local: bool = False
    tier: str = "unknown"
    ts: str = field(default_factory=_now_iso)
    # When set (e.g. by the billing importer), this overrides the
    # registry-computed cost. Used when the source-of-truth is the
    # provider's own invoice rather than our pricing table.
    explicit_cost_usd: float | None = None

    @property
    def cost_usd(self) -> float:
        if self.explicit_cost_usd is not None:
            return self.explicit_cost_usd
        key = self._registry_key()
        if key is None:
            return 0.0
        return reg.estimate_cost_usd(
            key,
            self.input_tokens,
            self.output_tokens,
            cached_input_tokens=self.cached_input_tokens,
        )

    def _registry_key(self) -> str | None:
        # Try direct key first.
        direct = f"{self.provider}/{self.model}"
        if direct in reg.MODELS:
            return direct
        # Then match by registry entry's stored model name (handles long IDs
        # like "claude-haiku-4-5-20251001" against short keys like
        # "anthropic/claude-haiku-4-5").
        for k, info in reg.MODELS.items():
            if info.provider != self.provider:
                continue
            if info.model == self.model:
                return k
            # Handle dated suffixes by prefix-matching: "claude-haiku-4-5-..." vs "claude-haiku-4-5".
            short = k.split("/", 1)[1]
            if self.model.startswith(short) or short.startswith(self.model):
                return k
        return None

    def as_row(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "ts": self.ts,
            "provider": self.provider,
            "model": self.model,
            "is_local": int(self.is_local),
            "tier": self.tier,
            "input_tokens": self.input_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "output_tokens": self.output_tokens,
            "tool_calls": self.tool_calls,
            "latency_ms": self.latency_ms,
            "cost_usd": self.cost_usd,
            "retry_index": self.retry_index,
            "success": int(self.success),
            "prompt_hash": _hash(self.prompt),
            "response_hash": _hash(self.response),
        }


def record_call(store: IndexStore, call: ModelCall) -> int:
    return store.insert_model_call(call.as_row())
