from wattclaw.routing.model_router import choose_model


def test_cached_input_lowers_estimated_cost():
    no_cache = choose_model(
        "Update the auth handler", prompt_tokens=20_000, files_used=4,
    )
    with_cache = choose_model(
        "Update the auth handler", prompt_tokens=20_000, files_used=4,
        cached_input_tokens=18_000,
    )
    # With most input cached, the cost falls — same model or cheaper one chosen.
    assert with_cache.estimated_cost_usd < no_cache.estimated_cost_usd
    assert with_cache.cached_input_tokens == 18_000


def test_cache_aware_picks_cheapest_in_tier():
    # Both Sonnet (mid) and Haiku (cheap) fit a 30k prompt. Router should
    # default to the cheaper effective option.
    d = choose_model(
        "Update one endpoint", prompt_tokens=30_000, files_used=4,
    )
    assert d.model_key.startswith("anthropic/")
    # Haiku is the cheapest option at this size.
    assert "haiku" in d.model_key


def test_local_still_wins_on_easy_small():
    d = choose_model("explain function", prompt_tokens=2_000, files_used=2)
    assert d.model_key.startswith("local/")
