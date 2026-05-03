from pathlib import Path

from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.arch_drift import (
    LayerConfig, compute_drift, save_baseline,
)


def _edges(*pairs):
    return [{"src_file": s, "dst_file": d, "kind": "import"} for s, d in pairs]


def test_drift_zero_when_unchanged(tmp_path: Path):
    store = IndexStore(tmp_path)
    rid = store.upsert_repo({"repo": "x"})
    e = _edges(("a.py", "b.py"), ("b.py", "c.py"))
    save_baseline(store, rid, e)
    d = compute_drift(store, rid, e)
    assert d.drift_score == 0.0
    assert d.added_edges == []
    assert d.removed_edges == []


def test_drift_detects_added_and_removed(tmp_path: Path):
    store = IndexStore(tmp_path)
    rid = store.upsert_repo({"repo": "x"})
    save_baseline(store, rid, _edges(("a.py", "b.py"), ("b.py", "c.py")))
    cur = _edges(("a.py", "b.py"), ("b.py", "d.py"))   # c→d swap
    d = compute_drift(store, rid, cur)
    assert ("b.py", "d.py", "import") in d.added_edges
    assert ("b.py", "c.py", "import") in d.removed_edges
    assert d.drift_score > 0


def test_layer_config_loads_from_toml(tmp_path: Path):
    f = tmp_path / "layers.toml"
    f.write_text(
        '[layers]\n'
        'domain         = ["src/domain/*"]\n'
        'application    = ["src/application/*"]\n'
        'infrastructure = ["src/infra/*"]\n\n'
        '[allowed_dependencies]\n'
        'application    = ["domain"]\n'
        'infrastructure = ["application", "domain"]\n'
    )
    cfg = LayerConfig.from_file(f)
    assert cfg.layer_of("src/domain/order.py") == "domain"
    assert cfg.layer_of("src/infra/db.py") == "infrastructure"
    assert cfg.layer_of("src/random.py") is None
    assert "domain" in cfg.allowed["application"]


def test_drift_flags_layer_violation(tmp_path: Path):
    store = IndexStore(tmp_path)
    rid = store.upsert_repo({"repo": "x"})
    save_baseline(store, rid, [])
    # domain importing infrastructure is forbidden
    cur = _edges(("src/domain/order.py", "src/infra/db.py"))
    cfg = LayerConfig(
        layers={
            "domain":         ["src/domain/*"],
            "infrastructure": ["src/infra/*"],
        },
        allowed={"infrastructure": ["domain"]},   # domain has no allowed deps
    )
    d = compute_drift(store, rid, cur, cfg)
    assert len(d.layer_violations) == 1
    v = d.layer_violations[0]
    assert v["src_layer"] == "domain"
    assert v["dst_layer"] == "infrastructure"
