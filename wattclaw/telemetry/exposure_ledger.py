"""Record per-event repo-exposure metrics (how much of the repo left the machine)."""
from __future__ import annotations

from dataclasses import dataclass

from ..index.sqlite_store import IndexStore


@dataclass
class ExposureRecord:
    event_id: str
    repo_total_files: int = 0
    repo_estimated_tokens: int = 0
    files_selected: int = 0
    files_sent_to_cloud: int = 0
    selected_context_tokens: int = 0
    sensitive_files_blocked: int = 0
    secrets_redacted: int = 0

    @property
    def cloud_exposure_pct(self) -> float:
        if self.repo_estimated_tokens == 0:
            return 0.0
        return min(100.0, 100.0 * self.selected_context_tokens / self.repo_estimated_tokens)

    def as_row(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "repo_total_files": self.repo_total_files,
            "repo_estimated_tokens": self.repo_estimated_tokens,
            "files_selected": self.files_selected,
            "files_sent_to_cloud": self.files_sent_to_cloud,
            "selected_context_tokens": self.selected_context_tokens,
            "sensitive_files_blocked": self.sensitive_files_blocked,
            "secrets_redacted": self.secrets_redacted,
            "cloud_exposure_pct": self.cloud_exposure_pct,
        }


def record(store: IndexStore, e: ExposureRecord) -> None:
    store.upsert_context_packet(e.as_row())
