from pathlib import Path

from wattclaw.index.sqlite_store import IndexStore
from wattclaw.telemetry.cost_calculator import cost_for_event, token_totals_for_event
from wattclaw.telemetry.event_logger import start_event, complete_event
from wattclaw.telemetry.token_ledger import ModelCall, record_call


def test_record_calls_and_aggregate(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    evt = start_event(store, repo_id, "task", arm="wattclaw")

    # one cheap-tier call (Haiku) and one local call
    record_call(store, ModelCall(
        event_id=evt.event_id,
        provider="anthropic", model="claude-haiku-4-5-20251001",
        input_tokens=10_000, output_tokens=2_000,
        tier="cheap", success=True,
    ))
    record_call(store, ModelCall(
        event_id=evt.event_id,
        provider="local", model="qwen3-coder",
        input_tokens=5_000, output_tokens=1_000,
        tier="local", is_local=True, success=False,
    ))
    complete_event(store, evt, status="success")

    tokens = token_totals_for_event(store, evt.event_id)
    assert tokens["input_tokens"] == 15_000
    assert tokens["output_tokens"] == 3_000

    cost = cost_for_event(store, evt.event_id)
    # Haiku: 10k input @ $1/M + 2k output @ $5/M = $0.01 + $0.01 = $0.02
    # Local: $0
    assert abs(cost.total_cost_usd - 0.02) < 1e-6
    assert cost.successful_calls == 1
    assert cost.failed_cost_usd == 0.0   # the local call was free
    assert cost.by_tier["cheap"] > 0
    assert cost.by_tier["local"] == 0.0
