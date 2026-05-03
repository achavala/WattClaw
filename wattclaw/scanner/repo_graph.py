"""Layer 2 — Repo Context Graph.

Builds three additional maps on top of the existing dep_graph:
  - Ownership map  (file → top author, contributor count) via `git log`
  - Test map       (source file → tests likely covering it)
  - Risk map       (file → numeric risk score from blast_radius weights)

These let the Intent Classifier (Layer 3) and the Quality Guardian
(Layer 5) make sharper decisions: which files are dangerous to touch,
which tests must run after a change, who to flag as code reviewer.

All inputs are local; no third-party calls. Each map is a plain dict so
they can be serialized into the evidence packet.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from ..telemetry.quality_ledger import DEFAULT_RISK_WEIGHTS

# A test is "likely covering" a source file when its filename is the source
# stem with a test prefix/suffix (test_X.py, X.test.ts) or when it imports
# from the source's module. Cheap-but-good for the MVP.
_TEST_NAME_PATTERNS = [
    re.compile(r"^test[_-]?(.+)\.(?:py|js|ts|tsx|jsx)$", re.IGNORECASE),
    re.compile(r"^(.+)[._]test\.(?:py|js|ts|tsx|jsx)$", re.IGNORECASE),
    re.compile(r"^(.+)[._]spec\.(?:py|js|ts|tsx|jsx)$", re.IGNORECASE),
]


@dataclass
class OwnerInfo:
    top_author: str | None
    contributor_count: int
    last_change_iso: str | None


@dataclass
class RepoGraph:
    ownership: dict[str, OwnerInfo] = field(default_factory=dict)   # path → owner info
    tests_for: dict[str, list[str]] = field(default_factory=dict)    # source → [tests]
    risk: dict[str, float] = field(default_factory=dict)             # path → risk weight

    def to_dict(self) -> dict:
        return {
            "ownership": {k: {"top_author": v.top_author,
                              "contributor_count": v.contributor_count,
                              "last_change_iso": v.last_change_iso}
                          for k, v in self.ownership.items()},
            "tests_for": self.tests_for,
            "risk": self.risk,
        }


def _git_log_authors(repo_root: Path, path: str) -> tuple[str | None, int, str | None]:
    """Return (top_author, contributor_count, last_change_iso) for one file."""
    try:
        out = subprocess.run(
            ["git", "log", "--format=%an|%aI", "--", path],
            cwd=str(repo_root),
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError):
        return None, 0, None
    if not out:
        return None, 0, None
    counts: dict[str, int] = {}
    last_iso: str | None = None
    for line in out.splitlines():
        author, _, iso = line.partition("|")
        counts[author] = counts.get(author, 0) + 1
        if last_iso is None and iso:
            last_iso = iso
    if not counts:
        return None, 0, last_iso
    top = max(counts.items(), key=lambda kv: kv[1])[0]
    return top, len(counts), last_iso


def build_ownership(repo_root: str | Path, files: Iterable[dict],
                    *, max_files: int = 500) -> dict[str, OwnerInfo]:
    """Run `git log` per file, capped to avoid pathological scans."""
    root = Path(repo_root)
    out: dict[str, OwnerInfo] = {}
    for i, f in enumerate(files):
        if i >= max_files:
            break
        path = f["path"]
        top, count, last = _git_log_authors(root, path)
        if top is None and count == 0:
            continue
        out[path] = OwnerInfo(top_author=top, contributor_count=count,
                               last_change_iso=last)
    return out


def _stem(name: str) -> str:
    return Path(name).stem.lower()


def build_test_map(files: Iterable[dict]) -> dict[str, list[str]]:
    """Map source file → list of test files likely to cover it.

    Uses filename patterns plus stem matching: a test named `test_router.py`
    or `router.test.ts` covers any source file whose stem is `router`.
    """
    files_list = list(files)
    test_files = [f for f in files_list if f.get("is_test")]
    source_files = [f for f in files_list if not f.get("is_test")]

    # Index sources by stem.
    sources_by_stem: dict[str, list[str]] = {}
    for s in source_files:
        sources_by_stem.setdefault(_stem(s["path"]), []).append(s["path"])

    out: dict[str, list[str]] = {}
    for tf in test_files:
        name = Path(tf["path"]).name
        target_stem: str | None = None
        for pat in _TEST_NAME_PATTERNS:
            m = pat.match(name)
            if m:
                target_stem = m.group(1).lower()
                break
        if not target_stem:
            continue
        for src_path in sources_by_stem.get(target_stem, []):
            out.setdefault(src_path, []).append(tf["path"])
    return out


def score_risk(files: Iterable[dict],
               weights: list[tuple[str, int]] | None = None) -> dict[str, float]:
    """Per-file risk score using the same weights the blast_radius KPI uses."""
    weights = weights or DEFAULT_RISK_WEIGHTS
    out: dict[str, float] = {}
    for f in files:
        path = f["path"]
        for needle, w in weights:
            if needle in path:
                out[path] = float(w)
                break
        else:
            out[path] = 1.0
    return out


def build_repo_graph(
    repo_root: str | Path, files: list[dict],
    *, with_ownership: bool = True, max_owner_files: int = 500,
) -> RepoGraph:
    g = RepoGraph(
        tests_for=build_test_map(files),
        risk=score_risk(files),
    )
    if with_ownership:
        g.ownership = build_ownership(repo_root, files,
                                       max_files=max_owner_files)
    return g
