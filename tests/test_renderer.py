from pathlib import Path

from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo
from wattclaw.telemetry.evidence_packet import build_packet
from wattclaw.telemetry.renderer import render_html, render_markdown


def _seed(tmp_path: Path) -> tuple[IndexStore, str]:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def a():\n    return 1\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo(res["summary"])
    store.replace_files(repo_id, res["files"])
    store.replace_test_commands(repo_id, res["summary"]["test_commands"])
    bench = run_bench(store, repo_id, tmp_path, "explain a")
    return store, bench.wattclaw_event_id


def test_markdown_renderer_includes_proof_labels(tmp_path: Path):
    store, eid = _seed(tmp_path)
    pkt = build_packet(store, eid)
    md = render_markdown(pkt)
    assert "## Proof legend" in md
    assert "calculated_from_provider_pricing" in md
    assert "estimated_with_confidence_band" in md
    assert pkt["packet_hash"] in md


def test_html_renderer_well_formed(tmp_path: Path):
    store, eid = _seed(tmp_path)
    pkt = build_packet(store, eid)
    html = render_html(pkt)
    assert html.startswith("<!doctype html>")
    assert "</html>" in html
    assert pkt["packet_hash"] in html
    assert "WattClaw evidence packet" in html
