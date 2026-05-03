from pathlib import Path

import pytest

prom = pytest.importorskip("prometheus_client")

from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.observability import _new_registry, collect_for, render_text
from wattclaw.scanner.repo_scanner import scan_repo


def _seed(tmp_path: Path) -> tuple[IndexStore, int]:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "x.py").write_text("def f(): return 1\n" * 40)
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    run_bench(store, rid, tmp_path, "tweak f")
    return store, rid


def test_render_text_is_valid_prometheus(tmp_path: Path):
    store, rid = _seed(tmp_path)
    body = render_text(store, rid, "demo")
    text = body.decode("utf-8")
    # All headline metrics present + at least one HELP/TYPE
    assert "wattclaw_events_total" in text
    assert "wattclaw_cost_usd_total" in text
    assert "wattclaw_failed_cost_usd_total" in text
    assert "wattclaw_kwh_estimate_mid" in text
    assert "wattclaw_avoidable_cost_usd" in text
    assert "wattclaw_cloud_exposure_pct" in text
    assert "# HELP" in text
    assert "# TYPE" in text


def test_collect_for_updates_gauges(tmp_path: Path):
    store, rid = _seed(tmp_path)
    r = _new_registry()
    collect_for(store, rid, "demo", r)
    val = r.cost_total.labels(repo="demo")._value.get()
    assert val > 0                              # baseline arm cost > 0
