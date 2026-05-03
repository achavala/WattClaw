"""Pricing + capability registry for known providers/models.

Prices are per 1M tokens, sourced from public pricing pages as of 2026-05.
Customers can override via .wattclaw/pricing.toml — see load_overrides().
All cost numbers in WattClaw flow through this table — never hardcode prices
elsewhere; bump telemetry.versions.PRICING_VERSION when this file changes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

try:
    import tomllib  # type: ignore  # Python 3.11+
except ImportError:  # pragma: no cover
    import tomli as tomllib  # type: ignore


@dataclass(frozen=True)
class ModelInfo:
    provider: str
    model: str
    input_price_per_mtok: float       # USD per 1,000,000 input tokens
    output_price_per_mtok: float      # USD per 1,000,000 output tokens
    tier: str                          # "local" | "cheap" | "mid" | "frontier"
    is_local: bool = False
    # Cached-input price for prompt-cache hits. None = bill at full input rate.
    cached_input_price_per_mtok: float | None = None
    # Cache-write surcharge (Anthropic charges ~25% more on first write).
    cache_write_price_per_mtok: float | None = None


MODELS: dict[str, ModelInfo] = {
    # --- local: zero marginal cost ---
    "local/qwen3-coder": ModelInfo(
        provider="local", model="qwen3-coder",
        input_price_per_mtok=0.0, output_price_per_mtok=0.0,
        tier="local", is_local=True,
    ),
    "local/llama3.1": ModelInfo(
        provider="local", model="llama3.1",
        input_price_per_mtok=0.0, output_price_per_mtok=0.0,
        tier="local", is_local=True,
    ),

    # --- Anthropic (per anthropic.com pricing; cached-input ~10% of input) ---
    "anthropic/claude-haiku-4-5": ModelInfo(
        provider="anthropic", model="claude-haiku-4-5-20251001",
        input_price_per_mtok=1.0, output_price_per_mtok=5.0, tier="cheap",
        cached_input_price_per_mtok=0.10, cache_write_price_per_mtok=1.25,
    ),
    "anthropic/claude-sonnet-4-6": ModelInfo(
        provider="anthropic", model="claude-sonnet-4-6",
        input_price_per_mtok=3.0, output_price_per_mtok=15.0, tier="mid",
        cached_input_price_per_mtok=0.30, cache_write_price_per_mtok=3.75,
    ),
    "anthropic/claude-opus-4-7": ModelInfo(
        provider="anthropic", model="claude-opus-4-7",
        input_price_per_mtok=5.0, output_price_per_mtok=25.0, tier="frontier",
        cached_input_price_per_mtok=0.50, cache_write_price_per_mtok=6.25,
    ),

    # --- OpenAI (per openai.com/api/pricing; GPT-5.5 cached input $0.50/M) ---
    "openai/gpt-5.5": ModelInfo(
        provider="openai", model="gpt-5.5",
        input_price_per_mtok=5.0, output_price_per_mtok=30.0, tier="frontier",
        cached_input_price_per_mtok=0.50,
    ),
}


def get(model_key: str) -> ModelInfo:
    if model_key not in MODELS:
        raise KeyError(f"Unknown model: {model_key}. Known: {list(MODELS)}")
    return MODELS[model_key]


def estimate_cost_usd(
    model_key: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float:
    """Cost in USD. Cached-input tokens bill at the cheaper cache rate when defined.

    `prompt_tokens` is the *fresh* (non-cached) input. Pass cached separately so
    customers can see the cache discount in their evidence packet.
    """
    info = get(model_key)
    cached_rate = (
        info.cached_input_price_per_mtok
        if info.cached_input_price_per_mtok is not None
        else info.input_price_per_mtok
    )
    write_rate = (
        info.cache_write_price_per_mtok
        if info.cache_write_price_per_mtok is not None
        else info.input_price_per_mtok
    )
    return (
        prompt_tokens / 1_000_000 * info.input_price_per_mtok
        + cached_input_tokens / 1_000_000 * cached_rate
        + cache_write_tokens / 1_000_000 * write_rate
        + completion_tokens / 1_000_000 * info.output_price_per_mtok
    )


def models_by_tier(tier: str) -> list[str]:
    return [k for k, v in MODELS.items() if v.tier == tier]


# ---- Pricing overrides ----

# Fields that can be overridden per model in pricing.toml.
_OVERRIDABLE = {
    "input_price_per_mtok", "output_price_per_mtok",
    "cached_input_price_per_mtok", "cache_write_price_per_mtok", "tier",
}


def load_overrides(path: str | Path) -> int:
    """Apply overrides from a TOML file. Returns the number of models touched.

    Format:
      [models."anthropic/claude-sonnet-4-6"]
      input_price_per_mtok = 2.5
      output_price_per_mtok = 12.0
      cached_input_price_per_mtok = 0.25

      [models."local/qwen3-coder"]
      input_price_per_mtok = 0.0001     # if you want to attribute local electricity cost
    """
    p = Path(path)
    if not p.exists():
        return 0
    data = tomllib.loads(p.read_text())
    models = data.get("models") or {}
    touched = 0
    for key, fields in models.items():
        if key not in MODELS:
            continue
        kwargs = {k: v for k, v in fields.items() if k in _OVERRIDABLE}
        if not kwargs:
            continue
        MODELS[key] = replace(MODELS[key], **kwargs)
        touched += 1
    return touched


def auto_load_overrides(repo_root: str | Path) -> int:
    """Load overrides from `<repo>/.wattclaw/pricing.toml` if present."""
    return load_overrides(Path(repo_root) / ".wattclaw" / "pricing.toml")
