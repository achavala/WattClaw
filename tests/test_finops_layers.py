"""Tests for the new Layer 2 / Layer 5 / Audit surfaces."""
from __future__ import annotations

import subprocess
from pathlib import Path

from wattclaw.finops.audit_report import render_audit_md, run_audit
from wattclaw.finops.quality_guardian import run_quality_gates
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_graph import (
    build_repo_graph, build_test_map, score_risk,
)
from wattclaw.scanner.repo_scanner import scan_repo
from wattclaw.telemetry.event_logger import complete_event, start_event
from wattclaw.telemetry.token_ledger import ModelCall, record_call


# ---- Repo Graph ----

def test_test_map_links_test_to_source():
    files = [
        {"path": "src/router.py", "is_test": False},
        {"path": "src/engine.py", "is_test": False},
        {"path": "tests/test_router.py", "is_test": True},
        {"path": "tests/engine.test.py", "is_test": True},
    ]
    m = build_test_map(files)
    assert "src/router.py" in m
    assert "tests/test_router.py" in m["src/router.py"]
    assert "src/engine.py" in m
    assert "tests/engine.test.py" in m["src/engine.py"]


def test_score_risk_assigns_critical_paths_high_weight():
    files = [
        {"path": "src/auth/session.py", "is_test": False},
        {"path": "README.md", "is_test": False},
        {"path": "src/components/button.tsx", "is_test": False},
        {"path": ".env", "is_test": False},
    ]
    risk = score_risk(files)
    assert risk[".env"] == 10
    assert risk["src/auth/session.py"] == 10
    assert risk["src/components/button.tsx"] == 2
    assert risk["README.md"] == 1


def test_build_repo_graph_no_ownership(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text("def route(): pass\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_router.py").write_text("def test_x(): pass\n")
    files = scan_repo(tmp_path)["files"]
    g = build_repo_graph(tmp_path, files, with_ownership=False)
    assert g.ownership == {}
    assert "src/router.py" in g.tests_for
    assert g.risk["src/router.py"] >= 1


def test_build_repo_graph_with_ownership(tmp_path: Path):
    """Skip if git is unavailable; otherwise verify ownership map populates."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text("def route(): pass\n")
    try:
        subprocess.run(["git", "init", "-b", "main"], cwd=tmp_path,
                        check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=tmp_path,
                        check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path,
                        check=True, capture_output=True)
        subprocess.run(["git", "add", "."], cwd=tmp_path, check=True,
                        capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path,
                        check=True, capture_output=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return  # skip if git unavailable
    files = scan_repo(tmp_path)["files"]
    g = build_repo_graph(tmp_path, files, with_ownership=True)
    assert "src/router.py" in g.ownership
    assert g.ownership["src/router.py"].top_author == "T"
    assert g.ownership["src/router.py"].contributor_count == 1


# ---- Quality Guardian ----

def test_run_quality_gates_returns_report_no_crash(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    report = run_quality_gates(tmp_path)
    assert report.overall_status in {"pass", "fail", "partial"}
    # Each gate has a status; nothing crashed
    for g in report.gates:
        assert g.status in {"pass", "fail", "not_installed", "not_run"}


# ---- Audit Report ----

def _seed_audit_data(tmp_path: Path) -> tuple[IndexStore, int]:
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    # routine task on Opus → MODEL_MISROUTE
    e1 = start_event(store, repo_id, "fix typo in docs", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=e1.event_id, provider="anthropic", model="claude-opus-4-7",
        input_tokens=2_000, output_tokens=500, tier="frontier", success=True,
    ))
    complete_event(store, e1, status="success")
    # large input → FULL_REPO_SCAN
    e2 = start_event(store, repo_id, "add login feature", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=e2.event_id, provider="anthropic", model="claude-sonnet-4-6",
        input_tokens=500_000, output_tokens=2_000, tier="mid", success=True,
    ))
    complete_event(store, e2, status="success")
    return store, repo_id


def test_audit_report_finds_avoidable_spend(tmp_path: Path):
    store, rid = _seed_audit_data(tmp_path)
    f = run_audit(store, rid, repo_label="demo")
    assert f.total_spend_usd > 0
    assert f.avoidable_spend_usd > 0
    assert f.recommended_monthly_usd < f.total_spend_usd
    assert f.confidence in {"low", "medium", "high"}
    assert f.quality_risk in {"low", "medium", "high"}
    # Top recommendations are populated
    assert len(f.top_waste_recommendations) >= 1


def test_audit_markdown_renders_executive_blocks(tmp_path: Path):
    store, rid = _seed_audit_data(tmp_path)
    f = run_audit(store, rid, repo_label="demo")
    md = render_audit_md(f)
    assert "# AI Coding Bill Audit — demo" in md
    assert "## Executive headline" in md
    assert "Avoidable spend identified" in md
    assert "## Where the money went" in md
    assert "## Waste classification" in md
    assert "## Top recommendations" in md
    assert "## Methodology" in md


def test_audit_avoidable_never_exceeds_total(tmp_path: Path):
    """Regression: a single call that triggers multiple waste types
    must not double-count savings."""
    store, rid = _seed_audit_data(tmp_path)
    f = run_audit(store, rid, repo_label="demo")
    assert f.avoidable_spend_usd <= f.total_spend_usd + 1e-6
    assert f.recommended_monthly_usd >= 0


def test_audit_honors_explicit_cost_from_billing_csv(tmp_path: Path):
    """The billing importer's explicit `cost` column must survive into the audit."""
    from wattclaw.finops.billing_importer import import_file
    csv = tmp_path / "bill.csv"
    csv.write_text(
        "date,model,cost,tokens\n"
        "2026-04-30,claude-opus-4-7,42.17,1000000\n"
        "2026-04-30,claude-opus-4-7,18.50,400000\n"
    )
    store = IndexStore(tmp_path)
    rid = store.upsert_repo({"repo": "x"})
    import_file(store, rid, csv)
    f = run_audit(store, rid, repo_label="bill")
    # CSV totals exactly: $42.17 + $18.50 = $60.67
    assert abs(f.total_spend_usd - 60.67) < 0.01


def test_audit_handles_empty_repo(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "empty"})
    f = run_audit(store, repo_id, repo_label="empty")
    assert f.total_spend_usd == 0
    assert f.avoidable_spend_usd == 0
    assert f.confidence == "low"
