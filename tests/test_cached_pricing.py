from wattclaw.routing import provider_registry as reg


def test_cached_input_billed_at_cached_rate():
    # Sonnet: $3 input, $0.30 cached, $15 output per 1M tokens.
    # 1M fresh + 1M cached + 1M output → $3 + $0.30 + $15 = $18.30
    cost = reg.estimate_cost_usd(
        "anthropic/claude-sonnet-4-6",
        prompt_tokens=1_000_000,
        completion_tokens=1_000_000,
        cached_input_tokens=1_000_000,
    )
    assert abs(cost - 18.30) < 1e-6


def test_cached_input_zero_when_unused():
    direct = reg.estimate_cost_usd("anthropic/claude-haiku-4-5", 100_000, 10_000)
    same = reg.estimate_cost_usd(
        "anthropic/claude-haiku-4-5", 100_000, 10_000, cached_input_tokens=0,
    )
    assert direct == same


def test_models_without_cache_price_bill_at_input_rate():
    # local has no cached price; cached tokens should bill at $0 (input rate).
    cost = reg.estimate_cost_usd(
        "local/qwen3-coder", 1_000_000, 1_000_000, cached_input_tokens=1_000_000,
    )
    assert cost == 0.0


def test_cache_write_surcharge():
    # Anthropic charges ~25% premium on cache writes.
    cost = reg.estimate_cost_usd(
        "anthropic/claude-sonnet-4-6",
        prompt_tokens=0,
        completion_tokens=0,
        cache_write_tokens=1_000_000,
    )
    assert abs(cost - 3.75) < 1e-6
