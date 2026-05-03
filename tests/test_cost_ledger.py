from pathlib import Path

from wattclaw.index.sqlite_store import IndexStore
from wattclaw.routing import provider_registry as reg
from wattclaw.telemetry.cost_ledger import LedgerEntry, record
from wattclaw.telemetry.savings_report import build_report


def test_provider_registry_pricing():
    cost = reg.estimate_cost_usd("anthropic/claude-sonnet-4-6", 1_000_000, 1_000_000)
    # input $3 + output $15 per 1M tokens
    assert abs(cost - 18.0) < 1e-6


def test_local_model_zero_cost():
    cost = reg.estimate_cost_usd("local/qwen3-coder", 100_000, 100_000)
    assert cost == 0.0


def test_ledger_records_entries(tmp_path: Path):
    with IndexStore(tmp_path) as store:
        repo_id = store.upsert_repo({"repo": "x", "file_count": 0})
        entry = LedgerEntry(
            repo_id=repo_id,
            task="fix bug",
            provider="anthropic",
            model="claude-sonnet-4-6",
            prompt_tokens=10_000,
            completion_tokens=2_000,
            baseline_tokens=400_000,
            files_used=5,
            files_total=300,
            success=True,
        )
        eid = record(store, entry)
        assert eid > 0

        report = build_report(store, repo_id)
        assert report.tasks == 1
        assert report.prompt_tokens == 10_000
        assert report.baseline_tokens == 400_000
        assert report.tokens_saved == 390_000
        # Sonnet: 10k input @ $3/M + 2k output @ $15/M = $0.03 + $0.03 = $0.06
        assert abs(report.cost_usd - 0.06) < 1e-6
        # Baseline: Opus 4.7: 400k input @ $5/M + 2k output @ $25/M = $2.0 + $0.05 = $2.05
        assert abs(report.baseline_cost_usd - 2.05) < 1e-6
        assert report.cost_saved > 1.9


def test_empty_report(tmp_path: Path):
    with IndexStore(tmp_path) as store:
        store.upsert_repo({"repo": "y"})
        report = build_report(store)
        assert report.tasks == 0
        assert report.tokens_saved == 0
