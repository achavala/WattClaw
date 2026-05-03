"""Create / clean up isolated git worktrees so patches never touch the user's main branch."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


def _run(args: list[str], cwd: str | Path) -> str:
    res = subprocess.run(args, cwd=str(cwd), check=True, capture_output=True, text=True)
    return res.stdout.strip()


def is_git_repo(path: str | Path) -> bool:
    try:
        _run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


@dataclass
class Worktree:
    path: str
    branch: str
    base_repo: str

    def remove(self) -> None:
        try:
            _run(["git", "worktree", "remove", "--force", self.path], cwd=self.base_repo)
        except subprocess.CalledProcessError:
            shutil.rmtree(self.path, ignore_errors=True)


def create_worktree(repo_root: str | Path, branch: str) -> Worktree:
    """Create `<repo_root>/.wattclaw/worktrees/<branch>` checked out at `branch`."""
    repo_root = str(Path(repo_root).resolve())
    if not is_git_repo(repo_root):
        raise RuntimeError(f"{repo_root} is not a git repo; worktrees require git")

    wt_dir = Path(repo_root) / ".wattclaw" / "worktrees" / branch
    if wt_dir.exists():
        shutil.rmtree(wt_dir, ignore_errors=True)
    wt_dir.parent.mkdir(parents=True, exist_ok=True)

    _run(["git", "worktree", "add", "-b", branch, str(wt_dir)], cwd=repo_root)
    return Worktree(path=str(wt_dir), branch=branch, base_repo=repo_root)
