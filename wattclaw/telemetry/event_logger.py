"""Open / close coding events. An event is one A/B trial of one task on one commit."""
from __future__ import annotations

import hashlib
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..index.sqlite_store import IndexStore


def _now_iso() -> str:
    # microseconds — pilot phase windows depend on event timestamps being
    # finer-grained than the human-eye second.
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _commit_sha(repo_root: str | Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root),
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def _task_hash(task: str) -> str:
    return hashlib.sha256(task.encode("utf-8")).hexdigest()[:16]


@dataclass
class Event:
    event_id: str
    repo_id: int
    task: str
    arm: str                       # 'baseline' or 'wattclaw'
    started_at: str
    commit_sha: str | None = None
    completed_at: str | None = None
    status: str = "running"

    def as_row(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "repo_id": self.repo_id,
            "commit_sha": self.commit_sha,
            "task": self.task,
            "task_hash": _task_hash(self.task),
            "arm": self.arm,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "status": self.status,
        }


def start_event(
    store: IndexStore, repo_id: int, task: str, arm: str = "wattclaw",
) -> Event:
    if arm not in {"baseline", "wattclaw"}:
        raise ValueError(f"arm must be 'baseline' or 'wattclaw', got {arm!r}")
    event = Event(
        event_id=f"wc_{uuid.uuid4().hex[:12]}",
        repo_id=repo_id,
        task=task,
        arm=arm,
        started_at=_now_iso(),
        commit_sha=_commit_sha(store.repo_root),
    )
    store.upsert_event(event.as_row())
    return event


def complete_event(store: IndexStore, event: Event, status: str = "success") -> None:
    event.completed_at = _now_iso()
    event.status = status
    store.upsert_event(event.as_row())
