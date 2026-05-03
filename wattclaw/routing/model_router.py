"""Decide which model to use for a task, given the compressed packet."""
from __future__ import annotations

from dataclasses import dataclass

from . import provider_registry as reg

# Hand-tuned thresholds — every routing decision is explainable.
LOCAL_MAX_PROMPT_TOKENS = 12_000
CHEAP_MAX_PROMPT_TOKENS = 60_000
MID_MAX_PROMPT_TOKENS = 180_000

# Keywords that signal an inherently hard task and should bypass local-first.
HARD_KEYWORDS = (
    "architecture", "refactor", "concurrency", "race", "deadlock",
    "schema migration", "security", "cryptography", "performance",
    "production incident", "outage",
)


@dataclass
class RoutingDecision:
    model_key: str
    reason: str
    estimated_cost_usd: float
    estimated_completion_tokens: int
    cached_input_tokens: int = 0


def _effective_cost(model_key: str, prompt_tokens: int,
                    completion_tokens: int, cached_input_tokens: int) -> float:
    """Cost given the cache split. Used as a tie-breaker between fitting tiers."""
    fresh = max(0, prompt_tokens - cached_input_tokens)
    return reg.estimate_cost_usd(
        model_key, fresh, completion_tokens, cached_input_tokens=cached_input_tokens,
    )


def _difficulty(task: str) -> str:
    lower = task.lower()
    if any(k in lower for k in HARD_KEYWORDS):
        return "hard"
    if len(task) > 500:
        return "hard"
    if len(task) > 160:
        return "medium"
    return "easy"


def choose_model(
    task: str,
    prompt_tokens: int,
    *,
    files_used: int,
    expected_completion_tokens: int = 1500,
    prefer_local: bool = True,
    cached_input_tokens: int = 0,
) -> RoutingDecision:
    """Pick a model.

    `cached_input_tokens` is the portion of `prompt_tokens` likely to hit the
    provider's prompt cache (e.g., the stable RepoDNA prefix on a re-run).
    When two cloud tiers fit the prompt budget, we tie-break on effective cost
    using each model's cached-input rate.
    """
    diff = _difficulty(task)

    # easy + small prompt + local model available → run locally
    if (
        prefer_local
        and diff == "easy"
        and prompt_tokens <= LOCAL_MAX_PROMPT_TOKENS
        and files_used <= 4
    ):
        key = "local/qwen3-coder"
        return RoutingDecision(
            model_key=key,
            reason=(
                f"easy task, {prompt_tokens} prompt tokens ≤ {LOCAL_MAX_PROMPT_TOKENS}, "
                f"{files_used} files — local model"
            ),
            estimated_cost_usd=0.0,
            estimated_completion_tokens=expected_completion_tokens,
        )

    # Build candidate set for the difficulty band, then tie-break on effective cost.
    candidates: list[str] = []
    if (diff == "easy" or diff == "medium") and prompt_tokens <= CHEAP_MAX_PROMPT_TOKENS:
        candidates += reg.models_by_tier("cheap")
    if prompt_tokens <= MID_MAX_PROMPT_TOKENS and diff != "hard":
        candidates += reg.models_by_tier("mid")
    if diff == "hard" and prompt_tokens <= MID_MAX_PROMPT_TOKENS:
        candidates += reg.models_by_tier("mid")
    candidates = [c for c in candidates if not reg.get(c).is_local]

    if candidates:
        # Pick lowest effective cost given the cache split. Stable on ties.
        scored = sorted(
            candidates,
            key=lambda k: (
                _effective_cost(k, prompt_tokens, expected_completion_tokens, cached_input_tokens),
                reg.get(k).input_price_per_mtok,
                k,
            ),
        )
        key = scored[0]
        info = reg.get(key)
        cost = _effective_cost(key, prompt_tokens, expected_completion_tokens, cached_input_tokens)
        cache_note = (
            f", {cached_input_tokens} cached" if cached_input_tokens else ""
        )
        return RoutingDecision(
            model_key=key,
            reason=(f"{diff} task, {prompt_tokens} prompt tokens{cache_note} — "
                    f"cheapest fitting tier ({info.tier})"),
            estimated_cost_usd=cost,
            estimated_completion_tokens=expected_completion_tokens,
            cached_input_tokens=cached_input_tokens,
        )

    # Frontier fallback — also pick the cheapest frontier given cache split.
    frontier_candidates = reg.models_by_tier("frontier") or ["anthropic/claude-opus-4-7"]
    key = sorted(
        frontier_candidates,
        key=lambda k: (
            _effective_cost(k, prompt_tokens, expected_completion_tokens, cached_input_tokens),
            k,
        ),
    )[0]
    cost = _effective_cost(key, prompt_tokens, expected_completion_tokens, cached_input_tokens)
    return RoutingDecision(
        model_key=key,
        reason=f"hard task, {prompt_tokens} prompt tokens — frontier model required",
        estimated_cost_usd=cost,
        estimated_completion_tokens=expected_completion_tokens,
        cached_input_tokens=cached_input_tokens,
    )
