from pathlib import Path

from wattclaw.finops.billing_importer import import_file, parse_cursor_csv, parse_claude_jsonl
from wattclaw.finops.cursor_rules import write_cursor_rules
from wattclaw.finops.policies import DEFAULT_POLICY, load_policy
from wattclaw.finops.runner import run_command
from wattclaw.finops.waste_classifier import (
    Waste, aggregate_by_type, classify_repo,
)
from wattclaw.index.sqlite_store import IndexStore


# ---- Cursor CSV importer ----

def test_parse_cursor_csv():
    csv = (
        "date,model,cost,tokens\n"
        "2026-04-30,claude-opus-4-7,42.17,1000000\n"
        "2026-04-30,claude-haiku-4-5,0.50,200000\n"
    )
    rows = parse_cursor_csv(csv)
    assert len(rows) == 2
    assert rows[0].registry_key() == "anthropic/claude-opus-4-7"
    # 80/20 token split when only `tokens` column is present
    assert rows[0].input_tokens == 800_000
    assert rows[0].output_tokens == 200_000
    assert rows[0].cost_usd == 42.17


def test_parse_claude_jsonl():
    jsonl = (
        '{"ts":"2026-05-01","model":"claude-opus-4-7",'
        '"usage":{"input_tokens":500000,"output_tokens":50000,"cache_read_input_tokens":100000}}\n'
        '{"ts":"2026-05-01","model":"claude-haiku-4-5",'
        '"usage":{"input_tokens":1000,"output_tokens":200}}\n'
    )
    rows = parse_claude_jsonl(jsonl)
    assert len(rows) == 2
    assert rows[0].input_tokens == 500_000
    assert rows[0].cached_input_tokens == 100_000
    assert rows[0].provider == "anthropic"


def test_import_file_csv_writes_event(tmp_path: Path):
    csv = tmp_path / "bill.csv"
    csv.write_text("date,model,cost,tokens\n2026-04-30,claude-opus-4-7,42.17,1000000\n")
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    result = import_file(store, repo_id, csv)
    assert result.rows == 1
    assert result.event_id is not None
    assert result.cost_total == 42.17


# ---- Waste classifier ----

def test_waste_classifier_detects_model_misroute(tmp_path: Path):
    """Routine task on a frontier model → MODEL_MISROUTE."""
    from wattclaw.telemetry.event_logger import start_event, complete_event
    from wattclaw.telemetry.token_ledger import ModelCall, record_call

    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    evt = start_event(store, repo_id, "fix typo in README", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=evt.event_id,
        provider="anthropic", model="claude-opus-4-7",
        input_tokens=2_000, output_tokens=500,
        tier="frontier", success=True,
    ))
    complete_event(store, evt, status="success")

    events = classify_repo(store, repo_id)
    types = {e.waste_type for e in events}
    assert Waste.MODEL_MISROUTE in types


def test_waste_classifier_detects_full_repo_scan(tmp_path: Path):
    from wattclaw.telemetry.event_logger import start_event, complete_event
    from wattclaw.telemetry.token_ledger import ModelCall, record_call

    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    evt = start_event(store, repo_id, "add feature", arm="wattclaw")
    record_call(store, ModelCall(
        event_id=evt.event_id,
        provider="anthropic", model="claude-sonnet-4-6",
        input_tokens=500_000, output_tokens=2_000,
        tier="mid", success=True,
    ))
    complete_event(store, evt, status="success")
    events = classify_repo(store, repo_id)
    assert any(e.waste_type == Waste.FULL_REPO_SCAN for e in events)


def test_aggregate_by_type():
    from wattclaw.finops.waste_classifier import WasteEvent
    events = [
        WasteEvent(Waste.MODEL_MISROUTE, "high", 10.0, 9.0, "x"),
        WasteEvent(Waste.MODEL_MISROUTE, "medium", 5.0, 4.0, "y"),
        WasteEvent(Waste.LOG_DUMP, "medium", 2.0, 1.4, "z"),
    ]
    summary = aggregate_by_type(events)
    assert summary["MODEL_MISROUTE"]["count"] == 2
    assert summary["MODEL_MISROUTE"]["savings"] == 13.0
    assert summary["LOG_DUMP"]["count"] == 1


# ---- Cursor rules generator ----

def test_write_cursor_rules(tmp_path: Path):
    written = write_cursor_rules(tmp_path)
    assert (tmp_path / ".cursorignore").exists()
    assert (tmp_path / ".cursor" / "rules" / "token-budget.mdc").exists()
    assert (tmp_path / ".cursor" / "rules" / "model-routing.mdc").exists()
    assert (tmp_path / ".cursor" / "rules" / "log-compression.mdc").exists()
    assert (tmp_path / ".cursor" / "rules" / "final-review.mdc").exists()
    assert len(written) == 5
    # Routing rule mentions Sonnet/Opus to match the policy
    routing = (tmp_path / ".cursor" / "rules" / "model-routing.mdc").read_text()
    assert "Haiku" in routing or "Composer" in routing
    assert "Opus" in routing


# ---- Policy loader ----

def test_default_policy_routes_routine_to_haiku():
    pol = DEFAULT_POLICY.for_task("fix small typo in README")
    assert "haiku" in pol.model
    assert pol.opus_allowed is False


def test_default_policy_routes_architecture_to_opus():
    pol = DEFAULT_POLICY.for_task("redesign architecture for the auth subsystem")
    assert "opus" in pol.model


def test_load_policy_falls_back_when_missing(tmp_path: Path):
    pol = load_policy(tmp_path)
    assert pol is DEFAULT_POLICY


# ---- Terminal runner ----

def test_runner_compresses_output_and_stores_raw(tmp_path: Path):
    # Write the fixture text to a file so the keywords don't appear in the
    # command string itself (which would leak into the compressed header).
    fixture = tmp_path / "test_output.txt"
    fixture.write_text(
        "INFO loading\n"
        "PASS test_a\n"
        "PASS test_b\n"
        "FAILED tests/test_x.py::test_y\n"
        "  AssertionError: expected 5 got 3\n"
        "Already up to date\n"
    )
    res = run_command(["cat", str(fixture)], repo_root=tmp_path)
    assert res.returncode == 0
    # Raw evidence preserved on disk
    raw = Path(res.raw_path)
    assert raw.exists()
    assert "INFO loading" in raw.read_text()
    # Compressed output keeps EXACT lines, drops INFO/banners
    assert "AssertionError: expected 5 got 3" in res.compressed
    assert "FAILED tests/test_x.py::test_y" in res.compressed
    assert "INFO loading" not in res.compressed
    assert "Already up to date" not in res.compressed
    # Counts populated
    assert res.counts["exact"] >= 1
    assert res.counts["drop"] >= 2
