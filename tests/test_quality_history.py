import subprocess
from pathlib import Path

from wattclaw.finops.quality_history import (
    install_git_hook, record_coverage, record_defect, record_merge,
    record_revert, trend,
)
from wattclaw.index.sqlite_store import IndexStore


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=str(cwd), check=True,
                        capture_output=True, text=True)
    return r.stdout.strip()


def _git_repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "T")
    return tmp_path


def test_revert_rate_and_ai_attribution(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    record_merge(store, repo_id, "aaa111", event_id="evt-1")  # AI-assisted
    record_merge(store, repo_id, "bbb222")                     # human
    record_merge(store, repo_id, "ccc333", event_id="evt-2")  # AI-assisted

    # Revert simulator (no git here): use raw insert with reverts_sha set.
    store.insert_quality_history({
        "repo_id": repo_id, "ts": "2026-05-03T10:00:00",
        "kind": "revert", "commit_sha": "rev1", "reverts_sha": "aaa111",
    })

    t = trend(store, repo_id)
    assert t.merges == 3
    assert t.ai_merges == 2
    assert t.reverts == 1
    assert t.ai_reverts == 1                       # rev1 reverts AI commit aaa111
    assert abs(t.revert_rate - 1/3) < 1e-6
    assert abs(t.ai_revert_rate - 0.5) < 1e-6      # 1 of 2 AI merges reverted


def test_defect_escape_and_coverage_delta(tmp_path: Path):
    store = IndexStore(tmp_path)
    repo_id = store.upsert_repo({"repo": "x"})
    for sha in ("a", "b", "c", "d"):
        record_merge(store, repo_id, sha)
    record_defect(store, repo_id, severity="high", commit_sha="a")
    record_defect(store, repo_id, severity="low",  commit_sha="b")
    record_coverage(store, repo_id, 78.5)
    record_coverage(store, repo_id, 82.1)
    t = trend(store, repo_id)
    assert t.defects == {"low": 1, "medium": 0, "high": 1}
    assert abs(t.defect_escape_rate - 0.5) < 1e-6
    assert abs(t.coverage_delta_pp - 3.6) < 1e-6


def test_record_revert_resolves_original_sha_via_git(tmp_path: Path):
    repo = _git_repo(tmp_path)
    (repo / "x.txt").write_text("hello")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "first commit")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "revert", "--no-edit", sha)
    revert_sha = _git(repo, "rev-parse", "HEAD")

    store = IndexStore(repo)
    repo_id = store.upsert_repo({"repo": "x"})
    record_merge(store, repo_id, sha, event_id="evt-1")
    record_revert(store, repo_id, repo, revert_sha)

    rows = store.quality_history_for(repo_id, kind="revert")
    assert len(rows) == 1
    assert rows[0]["reverts_sha"] == sha
    t = trend(store, repo_id)
    assert t.ai_reverts == 1


def test_install_git_hook_creates_executable(tmp_path: Path):
    repo = _git_repo(tmp_path)
    p = install_git_hook(repo)
    assert p.exists()
    assert p.stat().st_mode & 0o111                # executable
    body = p.read_text()
    assert "WattClaw post-commit hook" in body
    assert "wattclaw track-revert" in body
    # Idempotent — second call does not blow up
    p2 = install_git_hook(repo)
    assert p2 == p
