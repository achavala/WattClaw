import json
from pathlib import Path

from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.proof_pack import (
    SavingsAssumptions,
    generate_proof_pack,
    monthly_savings,
)
from wattclaw.scanner.repo_scanner import scan_repo


def test_monthly_savings_formula():
    s = monthly_savings(4.75, SavingsAssumptions(tasks_per_dev_per_day=8,
                                                  developers=100,
                                                  workdays_per_month=22))
    # 4.75 * 8 * 100 * 22 = 83_600
    assert s["monthly_savings_usd"] == 83600.00
    assert s["annual_savings_usd"] == 83600.00 * 12
    assert s["avg_savings_per_task_usd"] == 4.75


def _seed(tmp_path: Path) -> IndexStore:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "router.py").write_text("def route(): return 'cheap'\n" * 80)
    (tmp_path / "src" / "engine.py").write_text("def run(): return True\n" * 100)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    run_bench(store, rid, tmp_path, "fix the router")
    run_bench(store, rid, tmp_path, "speed up the engine")
    store.close()
    return IndexStore(tmp_path)


def test_generate_proof_pack_writes_all_artifacts(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _seed(repo)
    out = tmp_path / "pack"

    summary = generate_proof_pack([(str(repo), "demo")], out)

    # Required files
    assert (out / "01_executive_summary.md").exists()
    assert (out / "02_benchmark_report.html").exists()
    assert (out / "03_evidence_packets").is_dir()
    assert (out / "04_dashboard_screenshots" / "README.md").exists()
    assert (out / "05_cost_energy_methodology.md").exists()
    assert (out / "06_security_repo_exposure_report.md").exists()
    assert (out / "07_customer_demo_script.md").exists()
    assert (out / "08_pilot_pricing.md").exists()
    assert (out / "ai_coding_power_bill.html").exists()
    assert (out / "proof_pack.json").exists()

    # Evidence packets — one per event, both .html and .json
    packets = list((out / "03_evidence_packets").iterdir())
    html_packets = [p for p in packets if p.suffix == ".html"]
    json_packets = [p for p in packets if p.suffix == ".json"]
    # 2 bench runs × 2 arms = 4 packets in each format
    assert len(html_packets) == 4
    assert len(json_packets) == 4

    # JSON summary is well-formed and includes totals
    data = json.loads((out / "proof_pack.json").read_text())
    assert len(data["repos"]) == 1
    assert data["totals"]["baseline_cost_usd"] > data["totals"]["wattclaw_cost_usd"]
    assert data["monthly_savings"]["monthly_savings_usd"] >= 0


def test_power_bill_html_includes_proof_badges(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _seed(repo)
    out = tmp_path / "pack"
    generate_proof_pack([(str(repo), "demo")], out)
    html = (out / "ai_coding_power_bill.html").read_text()
    # All three proof tiers must appear
    assert 'class="badge measured"' in html
    assert 'class="badge calculated"' in html
    assert 'class="badge estimated"' in html
    # CFO callout
    assert "Monthly extrapolation" in html
    assert "Annual savings" in html


def test_executive_summary_lists_per_repo(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _seed(repo)
    out = tmp_path / "pack"
    generate_proof_pack([(str(repo), "demo")], out)
    md = (out / "01_executive_summary.md").read_text()
    assert "demo" in md
    assert "## CFO extrapolation" in md
    assert "## Audit" in md


def test_proof_pack_errors_when_no_index(tmp_path: Path):
    repo = tmp_path / "empty"
    repo.mkdir()
    try:
        generate_proof_pack([(str(repo), "empty")], tmp_path / "pack")
    except FileNotFoundError as e:
        assert "wattclaw scan" in str(e)
        return
    raise AssertionError("expected FileNotFoundError")
