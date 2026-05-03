from pathlib import Path

from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo
from wattclaw.telemetry.evidence_packet import (
    build_packet,
    store_packet,
    verify_packet,
)
from wattclaw.telemetry.savings_report import compare_event_pair, program_report


def _seed_repo(tmp_path: Path) -> IndexStore:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text("def route():\n    return 'cheap'\n" * 50)
    (tmp_path / "src" / "engine.py").write_text("def run():\n    return True\n" * 80)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_router.py").write_text("def test_x():\n    assert True\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")

    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo(res["summary"])
    store.replace_files(repo_id, res["files"])
    store.replace_test_commands(repo_id, res["summary"]["test_commands"])
    return store


def test_bench_creates_two_arms_and_packets(tmp_path: Path):
    store = _seed_repo(tmp_path)
    repo_id = store.get_repo_id()
    result = run_bench(store, repo_id, tmp_path, "fix the route function in router.py")

    assert result.baseline_event_id != result.wattclaw_event_id
    # cost: baseline runs Opus on the whole repo, wattclaw runs a smaller model
    # on a compressed packet — so wattclaw's $ should be strictly lower (or zero
    # for local). With our test repo it routes to local.
    assert result.wattclaw_cost_usd <= result.baseline_cost_usd
    assert result.wattclaw_input_tokens < result.baseline_input_tokens

    # both events should have evidence packets stored
    base_row = store.get_evidence_packet(result.baseline_event_id)
    wc_row = store.get_evidence_packet(result.wattclaw_event_id)
    assert base_row is not None and wc_row is not None
    assert base_row["packet_hash"] != wc_row["packet_hash"]


def test_evidence_packet_hash_is_stable(tmp_path: Path):
    store = _seed_repo(tmp_path)
    repo_id = store.get_repo_id()
    result = run_bench(store, repo_id, tmp_path, "fix the route function")

    pkt1 = build_packet(store, result.wattclaw_event_id)
    pkt2 = build_packet(store, result.wattclaw_event_id)
    # Same data → same canonical JSON → same hash.
    assert pkt1["packet_hash"] == pkt2["packet_hash"]
    # And verify() round-trips correctly.
    assert verify_packet(pkt1["canonical_json"], pkt1["packet_hash"])
    # Tampering breaks the hash.
    assert not verify_packet(pkt1["canonical_json"] + " ", pkt1["packet_hash"])


def test_compare_event_pair_kpis(tmp_path: Path):
    store = _seed_repo(tmp_path)
    repo_id = store.get_repo_id()
    result = run_bench(store, repo_id, tmp_path, "explain the engine module")
    cmp = compare_event_pair(store, result.baseline_event_id, result.wattclaw_event_id)
    rows = {r["kpi"]: r for r in cmp["rows"]}
    assert rows["Input tokens"]["savings_pct"] > 0
    # frontier-call savings: baseline used opus, wattclaw used a non-frontier
    assert rows["Frontier calls"]["savings_pct"] >= 0
    # proof labels are present and honest
    assert rows["AI cost (USD)"]["proof"] == "calculated_from_provider_pricing"
    assert rows["Estimated remote energy (kWh, mid)"]["proof"] == "estimated_with_confidence_band"


def test_program_report_counts_arms(tmp_path: Path):
    store = _seed_repo(tmp_path)
    repo_id = store.get_repo_id()
    run_bench(store, repo_id, tmp_path, "task one")
    run_bench(store, repo_id, tmp_path, "task two")
    rep = program_report(store, repo_id)
    assert rep.events == 4
    assert rep.baseline_events == 2
    assert rep.wattclaw_events == 2
    assert rep.frontier_avoidance_rate >= 0.0
