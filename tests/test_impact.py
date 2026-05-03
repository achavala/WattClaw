from pathlib import Path

from typer.testing import CliRunner

from wattclaw.cli import app
from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo


def _seed(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text(
        "def route():\n    return 'cheap'\n" * 60
    )
    (tmp_path / "src" / "engine.py").write_text(
        "def run():\n    return True\n" * 80
    )
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    run_bench(store, rid, tmp_path, "explain the engine module")
    run_bench(store, rid, tmp_path, "fix the router")
    store.close()


def test_impact_json_includes_proof_labels(tmp_path: Path):
    _seed(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["impact", "--repo", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.output
    import json
    data = json.loads(result.stdout)
    assert data["tasks_compared"] == 2
    assert data["dollars_saved"] > 0
    assert data["input_tokens_saved"] > 0
    assert "estimated_kwh_saved_band" in data
    assert data["proof_labels"]["kwh"] == "estimated_with_confidence_band"
    assert data["proof_labels"]["dollars"] == "calculated_from_provider_pricing"


def test_impact_errors_when_no_bench_yet(tmp_path: Path):
    _seed_minimal = tmp_path
    (tmp_path / "x.py").write_text("def x(): pass\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.close()
    runner = CliRunner()
    result = runner.invoke(app, ["impact", "--repo", str(tmp_path)])
    assert result.exit_code != 0
    assert "No A/B events" in result.stdout
