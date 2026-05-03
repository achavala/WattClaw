from pathlib import Path

from wattclaw.bench_matrix import STACKS, run_matrix
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo


def _seed(tmp_path: Path) -> tuple[IndexStore, int]:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text("def route(): return 'cheap'\n" * 60)
    (tmp_path / "src" / "engine.py").write_text("def run(): return True\n" * 60)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    return store, rid


def test_matrix_returns_one_result_per_stack(tmp_path: Path):
    store, rid = _seed(tmp_path)
    results = run_matrix(store, rid, tmp_path, "improve the router")
    assert len(results) == len(STACKS)
    names = {r.stack for r in results}
    assert names == set(STACKS.keys())


def test_full_stack_F_uses_fewer_files_than_A(tmp_path: Path):
    store, rid = _seed(tmp_path)
    results = {r.stack: r for r in run_matrix(store, rid, tmp_path,
                                                "improve the router")}
    # Stack A is "plain" with no policy → max_files cap is huge so it tends
    # to use everything available. Stack F is fully tuned → small file pick.
    assert results["F"].files_used <= results["A"].files_used
    # Cost-savings % should be positive in every stack (baseline is opus on
    # the full repo with 3 retries — even stack A's wattclaw arm beats it).
    for r in results.values():
        assert r.cost_savings_pct > 0


def test_firewall_only_active_in_C_and_later(tmp_path: Path):
    store, rid = _seed(tmp_path)
    results = {r.stack: r for r in run_matrix(store, rid, tmp_path,
                                                "improve the router")}
    assert results["A"].firewall_dropped_lines == 0
    assert results["B"].firewall_dropped_lines == 0
    assert results["C"].firewall_dropped_lines > 0
    assert results["F"].firewall_dropped_lines > 0
