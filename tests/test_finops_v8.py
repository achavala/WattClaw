"""Tests for v0.8.0 — intent classifier, budget guard, cost-per-PR/issue, pilot."""
from __future__ import annotations

from pathlib import Path

from wattclaw.finops.budget_guard import (
    Decision, evaluate, record,
)
from wattclaw.finops.cost_attribution import (
    cost_per_accepted_pr, cost_per_issue, cost_per_pr,
)
from wattclaw.finops.intent_classifier import Intent, classify
from wattclaw.finops.pilot import begin_optimize, finalize, init_pilot
from wattclaw.finops.quality_history import record_merge
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.telemetry.event_logger import complete_event, start_event
from wattclaw.telemetry.token_ledger import ModelCall, record_call


# ---- Intent classifier ----

def test_classify_explain():
    r = classify("Explain how the routing function picks a tier")
    assert r.intent == Intent.EXPLAIN
    assert r.recommended_tier == "cheap"
    assert r.confidence > 0.5


def test_classify_rename_uses_local():
    r = classify("rename the variable foo to bar everywhere")
    assert r.intent == Intent.RENAME
    assert r.recommended_tier == "local"


def test_classify_security_wins_over_fix_bug():
    """A task mentioning both 'fix' and 'security' should pick SECURITY_REVIEW."""
    r = classify("fix the SQL injection vulnerability in /api/users")
    assert r.intent == Intent.SECURITY_REVIEW
    assert "semgrep" in r.suggested_tools


def test_classify_architecture_picks_frontier():
    r = classify("redesign the architecture of the order-flow service")
    assert r.intent == Intent.ARCHITECTURE
    assert r.recommended_tier == "frontier"
    assert r.max_input_tokens <= 25_000


def test_classify_unknown_falls_back_to_mid():
    r = classify("zzzzzzzz")
    assert r.intent == Intent.UNKNOWN
    assert r.recommended_tier == "mid"


def test_classify_empty_returns_unknown():
    r = classify("")
    assert r.intent == Intent.UNKNOWN
    assert r.confidence == 0.0


# ---- Budget guard ----

def test_evaluate_allow_under_soft():
    d = evaluate(0.50, soft_cap_usd=1.00, hard_cap_usd=10.00, block_cap_usd=100)
    assert d.decision == Decision.ALLOW
    assert d.cap_usd == 1.00


def test_evaluate_warn_between_soft_and_hard():
    d = evaluate(5.00, soft_cap_usd=1.00, hard_cap_usd=10.00, block_cap_usd=100)
    assert d.decision == Decision.WARN


def test_evaluate_require_approval_between_hard_and_block():
    d = evaluate(50.00, soft_cap_usd=1.00, hard_cap_usd=10.00, block_cap_usd=100)
    assert d.decision == Decision.REQUIRE_APPROVAL


def test_evaluate_auto_approve_skips_approval_gate():
    d = evaluate(50.00, soft_cap_usd=1.00, hard_cap_usd=10.00,
                  block_cap_usd=100, auto_approve=True)
    assert d.decision == Decision.ALLOW


def test_evaluate_block_over_block_cap():
    d = evaluate(500.00, soft_cap_usd=1, hard_cap_usd=10, block_cap_usd=100)
    assert d.decision == Decision.BLOCK


def test_record_writes_audit_row(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    d = evaluate(2.50)
    record(store, repo_id, "test task", d, approved_by="alice")
    rows = store.budget_decisions_for(repo_id)
    assert len(rows) == 1
    assert rows[0]["decision"] == "warn"
    assert rows[0]["approved_by"] == "alice"


# ---- Cost-per-PR / Cost-per-issue ----

def _seed_pr_events(tmp_path: Path) -> tuple[IndexStore, int]:
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    e1 = start_event(store, repo_id, "fix login bug", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=e1.event_id, provider="anthropic",
        model="claude-sonnet-4-6", input_tokens=10_000, output_tokens=2_000,
        tier="mid", success=True,
    ))
    complete_event(store, e1, status="success")
    store.attach_event_metadata(e1.event_id, pr_number=42, issue_key="JIRA-100")

    e2 = start_event(store, repo_id, "another task", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=e2.event_id, provider="anthropic",
        model="claude-haiku-4-5-20251001", input_tokens=2_000, output_tokens=500,
        tier="cheap", success=True,
    ))
    complete_event(store, e2, status="success")
    store.attach_event_metadata(e2.event_id, pr_number=42)
    return store, repo_id


def test_cost_per_pr_groups_events(tmp_path: Path):
    store, repo_id = _seed_pr_events(tmp_path)
    groups = cost_per_pr(store, repo_id)
    assert len(groups) == 1
    g = groups[0]
    assert g.key == "#42"
    assert g.events == 2
    assert g.cost_usd > 0
    assert g.accepted is False


def test_cost_per_pr_marks_accepted_when_merged(tmp_path: Path):
    store, repo_id = _seed_pr_events(tmp_path)
    # Mark one of the events as merged via quality_history
    eids = [r["event_id"] for r in store.events_by_pr(repo_id)[42]]
    record_merge(store, repo_id, "abcdef0", event_id=eids[0])
    groups = cost_per_pr(store, repo_id)
    assert groups[0].accepted is True
    n, total, per = cost_per_accepted_pr(groups)
    assert n == 1
    assert per == groups[0].cost_usd


def test_cost_per_issue(tmp_path: Path):
    store, repo_id = _seed_pr_events(tmp_path)
    groups = cost_per_issue(store, repo_id)
    assert len(groups) == 1
    assert groups[0].key == "JIRA-100"


# ---- Pilot harness ----

def test_pilot_lifecycle_baseline_then_optimize_then_report(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    pid = init_pilot(store, repo_id, "Q2 pilot")
    assert pid > 0

    # Record an event during baseline phase
    e1 = start_event(store, repo_id, "baseline task", arm="baseline")
    record_call(store, ModelCall(
        event_id=e1.event_id, provider="anthropic",
        model="claude-opus-4-7", input_tokens=100_000, output_tokens=5_000,
        tier="frontier", success=True,
    ))
    complete_event(store, e1, status="success")

    begin_optimize(store, repo_id)

    # Record an event during optimized phase
    e2 = start_event(store, repo_id, "optimized task", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=e2.event_id, provider="anthropic",
        model="claude-haiku-4-5-20251001", input_tokens=5_000, output_tokens=1_000,
        tier="cheap", success=True,
    ))
    complete_event(store, e2, status="success")

    r = finalize(store, repo_id)
    assert r.pilot_name == "Q2 pilot"
    assert r.baseline.events == 1
    assert r.optimized.events == 1
    assert r.baseline.cost_usd > r.optimized.cost_usd
    assert r.cost_reduction_pct > 0
    assert r.token_reduction_pct > 0


def test_pilot_optimize_requires_active_baseline(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    try:
        begin_optimize(store, repo_id)
    except RuntimeError as e:
        assert "no active baseline" in str(e)
        return
    raise AssertionError("expected RuntimeError")


def test_pilot_finalize_works_without_explicit_optimize(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    init_pilot(store, repo_id, "quick pilot")
    e1 = start_event(store, repo_id, "task", arm="wattclaw")
    complete_event(store, e1, status="success")
    r = finalize(store, repo_id)
    # No optimize-phase split made → optimized window empty, baseline gets the event
    assert r.baseline.events >= 1
