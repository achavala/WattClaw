"""Architecture drift score.

Compare the current dep_graph against a stored baseline to detect:
  - new edges added since baseline
  - edges removed since baseline
  - layer-violation edges (a file in layer L imports from a layer that
    L is forbidden to depend on, per `.wattclaw/layers.toml`)

Layers config example (`.wattclaw/layers.toml`):
    [layers]
    domain         = ["src/domain/**"]
    application    = ["src/application/**"]
    infrastructure = ["src/infra/**", "src/adapters/**"]

    [allowed_dependencies]
    application    = ["domain"]
    infrastructure = ["application", "domain"]
    # domain depends on nothing else internally
"""
from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

try:
    import tomllib  # 3.11+
except ImportError:                                            # pragma: no cover
    import tomli as tomllib   # type: ignore

from ..index.sqlite_store import IndexStore


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _edges_canonical(edges: list[dict]) -> str:
    """Stable JSON for diffing across runs."""
    norm = sorted({(e["src_file"], e["dst_file"], e.get("kind", "import"))
                    for e in edges})
    return json.dumps(norm, separators=(",", ":"))


@dataclass
class LayerConfig:
    layers: dict[str, list[str]] = field(default_factory=dict)
    allowed: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: str | Path) -> "LayerConfig":
        p = Path(path)
        if not p.exists():
            return cls()
        data = tomllib.loads(p.read_text())
        return cls(
            layers=data.get("layers", {}) or {},
            allowed=data.get("allowed_dependencies", {}) or {},
        )

    def layer_of(self, path: str) -> str | None:
        for name, globs in self.layers.items():
            for g in globs:
                if fnmatch.fnmatch(path, g):
                    return name
        return None


@dataclass
class DriftReport:
    baseline_taken_at: str | None
    baseline_edge_count: int
    current_edge_count: int
    added_edges: list[tuple[str, str, str]]
    removed_edges: list[tuple[str, str, str]]
    layer_violations: list[dict]                  # {src, dst, src_layer, dst_layer}
    drift_score: float                            # 0.0 (none) → 1.0 (rewrite)

    def to_dict(self) -> dict:
        return {
            "baseline_taken_at": self.baseline_taken_at,
            "baseline_edge_count": self.baseline_edge_count,
            "current_edge_count": self.current_edge_count,
            "added_edges": [list(e) for e in self.added_edges],
            "removed_edges": [list(e) for e in self.removed_edges],
            "layer_violations": self.layer_violations,
            "drift_score": self.drift_score,
        }


def save_baseline(store: IndexStore, repo_id: int, edges: list[dict],
                  layers_path: str | Path | None = None) -> int:
    layers_json: str | None = None
    if layers_path and Path(layers_path).exists():
        layers_json = Path(layers_path).read_text()
    return store.upsert_arch_baseline({
        "repo_id": repo_id, "taken_at": _now_iso(),
        "edges_json": _edges_canonical(edges),
        "layers_json": layers_json,
    })


def compute_drift(store: IndexStore, repo_id: int,
                  current_edges: list[dict],
                  layer_config: LayerConfig | None = None) -> DriftReport:
    base = store.latest_arch_baseline(repo_id)
    base_set: set[tuple[str, str, str]] = set()
    base_taken: str | None = None
    if base is not None:
        base_taken = base["taken_at"]
        try:
            base_set = {tuple(t) for t in json.loads(base["edges_json"])}
        except (json.JSONDecodeError, TypeError):
            base_set = set()
    cur_set = {(e["src_file"], e["dst_file"], e.get("kind", "import"))
               for e in current_edges}
    added = sorted(cur_set - base_set)
    removed = sorted(base_set - cur_set)

    violations: list[dict] = []
    if layer_config and layer_config.allowed:
        for src, dst, _kind in cur_set:
            sl = layer_config.layer_of(src)
            dl = layer_config.layer_of(dst)
            if not sl or not dl or sl == dl:
                continue
            allowed_targets = set(layer_config.allowed.get(sl, []))
            if dl not in allowed_targets:
                violations.append({
                    "src": src, "dst": dst,
                    "src_layer": sl, "dst_layer": dl,
                })

    # Drift score: jaccard distance between baseline and current edge sets,
    # plus a violation penalty (each violation adds 0.02, capped at 0.5).
    union = len(base_set | cur_set) or 1
    diff = len(base_set ^ cur_set)
    score = diff / union
    score = min(1.0, score + min(0.5, 0.02 * len(violations)))

    return DriftReport(
        baseline_taken_at=base_taken,
        baseline_edge_count=len(base_set),
        current_edge_count=len(cur_set),
        added_edges=added,
        removed_edges=removed,
        layer_violations=violations,
        drift_score=round(score, 4),
    )
