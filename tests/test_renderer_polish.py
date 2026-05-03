from pathlib import Path

from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo
from wattclaw.telemetry.evidence_packet import build_packet
from wattclaw.telemetry.renderer import render_html, render_markdown


def _seed(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def a(): return 1\n" * 10)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    bench = run_bench(store, rid, tmp_path, "explain a")
    return store, bench.wattclaw_event_id


def test_markdown_includes_headline_kpi_table(tmp_path: Path):
    store, eid = _seed(tmp_path)
    pkt = build_packet(store, eid)
    md = render_markdown(pkt)
    assert "## Headline KPIs" in md
    assert "| KPI | Value | Proof |" in md
    assert "Total cost" in md
    assert "Cloud repo exposure" in md


def test_html_uses_color_coded_proof_badges(tmp_path: Path):
    store, eid = _seed(tmp_path)
    pkt = build_packet(store, eid)
    html = render_html(pkt)
    assert 'class="badge measured"' in html
    assert 'class="badge calculated"' in html
    assert 'class="badge estimated"' in html
    # Headline KPI cards
    assert 'class="grid"' in html
    assert 'class="card"' in html


def test_html_packet_hash_round_trips(tmp_path: Path):
    store, eid = _seed(tmp_path)
    pkt = build_packet(store, eid)
    html = render_html(pkt)
    assert pkt["packet_hash"] in html
