"""Apply unified-diff patches to a worktree."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class PatchResult:
    applied: bool
    stdout: str
    stderr: str


def apply_unified_diff(diff_text: str, worktree: str | Path) -> PatchResult:
    """Apply a unified diff via `git apply`. Returns PatchResult.applied = True on success."""
    proc = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        input=diff_text,
        cwd=str(worktree),
        capture_output=True,
        text=True,
    )
    return PatchResult(
        applied=(proc.returncode == 0),
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def write_files(file_writes: dict[str, str], worktree: str | Path) -> list[str]:
    """Last-resort fallback: overwrite files literally. Returns list of written paths."""
    written: list[str] = []
    root = Path(worktree)
    for rel, content in file_writes.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        written.append(rel)
    return written
