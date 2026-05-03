from wattclaw.routing.model_router import choose_model


def test_easy_small_routes_local():
    d = choose_model("explain function add", prompt_tokens=2_000, files_used=2)
    assert d.model_key.startswith("local/")
    assert d.estimated_cost_usd == 0.0


def test_medium_routes_cheap_or_mid():
    task = "Update the user signup endpoint to enforce email confirmation"
    d = choose_model(task, prompt_tokens=30_000, files_used=6)
    assert d.model_key.startswith("anthropic/")
    assert d.estimated_cost_usd > 0


def test_hard_keyword_forces_higher_tier():
    task = "Refactor the architecture for the auth subsystem to fix race conditions"
    d = choose_model(task, prompt_tokens=20_000, files_used=8)
    assert "sonnet" in d.model_key or "opus" in d.model_key


def test_huge_prompt_routes_frontier():
    d = choose_model("massive task", prompt_tokens=300_000, files_used=20)
    assert "opus" in d.model_key
