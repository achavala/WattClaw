"""Bug-escape rate / revert rate / coverage delta tracking.

Records signals into the durable `quality_history` SQLite table:
  - kind='merge'    — a PR / commit was merged (optionally AI-assisted)
  - kind='revert'   — a commit was reverted; reverts_sha names the original
  - kind='defect'   — a bug found post-merge (severity)
  - kind='coverage' — a coverage measurement at point in time

Plus a `wattclaw track-install-hook` command that drops a `post-commit`
git hook into `.git/hooks/post-commit`. The hook detects revert commits
(subject `Revert "..."`) and records them automatically.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..index.sqlite_store import IndexStore

REVERT_SUBJECT = re.compile(r'^Revert\s+"(.+?)"\s*$')


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _git_subject(repo_root: Path, sha: str) -> str | None:
    try:
        r = subprocess.run(
            ["git", "log", "-1", "--format=%s", sha],
            cwd=str(repo_root), capture_output=True, text=True, check=True,
            timeout=5,
        )
        return r.stdout.strip()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError):
        return None


def _git_find_reverted_sha(repo_root: Path, sha: str) -> str | None:
    """For a revert commit, find the SHA being reverted from the body."""
    try:
        r = subprocess.run(
            ["git", "log", "-1", "--format=%b", sha],
            cwd=str(repo_root), capture_output=True, text=True, check=True,
            timeout=5,
        )
        body = r.stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError):
        return None
    m = re.search(r"This reverts commit ([0-9a-f]{7,40})", body)
    return m.group(1) if m else None


def record_merge(store: IndexStore, repo_id: int, commit_sha: str,
                 *, pr_number: int | None = None, event_id: str | None = None) -> int:
    return store.insert_quality_history({
        "repo_id": repo_id, "ts": _now_iso(), "kind": "merge",
        "commit_sha": commit_sha, "pr_number": pr_number,
        "ai_assisted": int(bool(event_id)), "event_id": event_id,
    })


def record_revert(store: IndexStore, repo_id: int, repo_root: str | Path,
                  commit_sha: str) -> int:
    reverts = _git_find_reverted_sha(Path(repo_root), commit_sha)
    return store.insert_quality_history({
        "repo_id": repo_id, "ts": _now_iso(), "kind": "revert",
        "commit_sha": commit_sha, "reverts_sha": reverts,
    })


def record_defect(store: IndexStore, repo_id: int, *,
                  severity: str = "medium", commit_sha: str | None = None,
                  notes: str = "") -> int:
    if severity not in {"low", "medium", "high"}:
        raise ValueError(severity)
    return store.insert_quality_history({
        "repo_id": repo_id, "ts": _now_iso(), "kind": "defect",
        "commit_sha": commit_sha, "defect_severity": severity, "notes": notes,
    })


def record_coverage(store: IndexStore, repo_id: int,
                    coverage_pct: float, *, commit_sha: str | None = None) -> int:
    return store.insert_quality_history({
        "repo_id": repo_id, "ts": _now_iso(), "kind": "coverage",
        "commit_sha": commit_sha, "coverage_pct": float(coverage_pct),
    })


# ---- Trends ----

@dataclass
class QualityTrend:
    merges: int
    ai_merges: int
    reverts: int
    ai_reverts: int                 # reverts whose original was AI-assisted
    defects: dict[str, int]         # {'low': n, 'medium': n, 'high': n}
    coverage_first: float | None
    coverage_latest: float | None
    coverage_delta_pp: float | None  # percentage points (latest - first)

    @property
    def revert_rate(self) -> float:
        return (self.reverts / self.merges) if self.merges else 0.0

    @property
    def ai_revert_rate(self) -> float:
        return (self.ai_reverts / self.ai_merges) if self.ai_merges else 0.0

    @property
    def defect_escape_rate(self) -> float:
        total_defects = sum(self.defects.values())
        return (total_defects / self.merges) if self.merges else 0.0


def trend(store: IndexStore, repo_id: int) -> QualityTrend:
    rows = store.quality_history_for(repo_id)
    merges = [r for r in rows if r["kind"] == "merge"]
    reverts = [r for r in rows if r["kind"] == "revert"]
    defects = [r for r in rows if r["kind"] == "defect"]
    cov = [r for r in rows if r["kind"] == "coverage" and r["coverage_pct"] is not None]

    ai_merges = sum(1 for m in merges if int(m["ai_assisted"] or 0))
    # An AI-assisted revert: the SHA being reverted appears in our merges
    # list with ai_assisted=1.
    ai_merge_shas = {m["commit_sha"] for m in merges if int(m["ai_assisted"] or 0)}
    ai_reverts = sum(1 for r in reverts if (r["reverts_sha"] or "") in ai_merge_shas)

    sev_counts: dict[str, int] = {"low": 0, "medium": 0, "high": 0}
    for d in defects:
        sev = d["defect_severity"] or "medium"
        sev_counts[sev] = sev_counts.get(sev, 0) + 1

    cov_first = cov_last = cov_delta = None
    if cov:
        cov_first = float(cov[0]["coverage_pct"])
        cov_last = float(cov[-1]["coverage_pct"])
        cov_delta = cov_last - cov_first

    return QualityTrend(
        merges=len(merges), ai_merges=ai_merges,
        reverts=len(reverts), ai_reverts=ai_reverts,
        defects=sev_counts,
        coverage_first=cov_first, coverage_latest=cov_last,
        coverage_delta_pp=cov_delta,
    )


# ---- Git post-commit hook installer ----

POST_COMMIT_HOOK = """\
#!/usr/bin/env bash
# WattClaw post-commit hook — auto-record reverts.
# Installed by `wattclaw track-install-hook`.
set -e
SHA="$(git rev-parse HEAD)"
SUBJECT="$(git log -1 --format=%s)"
case "$SUBJECT" in
  Revert\\ \\\"*)
    if command -v wattclaw >/dev/null 2>&1; then
      wattclaw track-revert "$SHA" --repo "$(git rev-parse --show-toplevel)" \
        >/dev/null 2>&1 || true
    fi
    ;;
esac
"""


def install_git_hook(repo_root: str | Path) -> Path:
    """Drop `.git/hooks/post-commit`. Returns the path written."""
    root = Path(repo_root).resolve()
    hooks_dir = root / ".git" / "hooks"
    if not hooks_dir.exists():
        raise FileNotFoundError(f"{hooks_dir} not found — is this a git repo?")
    target = hooks_dir / "post-commit"
    # Preserve any existing hook by chaining.
    if target.exists():
        existing = target.read_text()
        if "WattClaw post-commit hook" in existing:
            return target  # already installed
        backup = hooks_dir / "post-commit.pre-wattclaw"
        if not backup.exists():
            shutil.copy(target, backup)
    target.write_text(POST_COMMIT_HOOK)
    target.chmod(0o755)
    return target
