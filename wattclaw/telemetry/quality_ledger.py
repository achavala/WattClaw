"""Record per-event engineering quality outcomes (tests, acceptance, blast radius)."""
from __future__ import annotations

from dataclasses import dataclass

from ..index.sqlite_store import IndexStore


# Risk weights for blast-radius scoring. Customizable per-repo via .wattclaw config.
DEFAULT_RISK_WEIGHTS: list[tuple[str, int]] = [
    # (substring, weight) — first match wins
    (".env", 10),
    ("secrets", 10),
    ("kubeconfig", 10),
    ("/auth/", 10),
    ("/payment", 10),
    ("/trading/", 10),
    ("execute", 8),
    ("infra/", 8),
    ("terraform", 8),
    ("kubernetes", 8),
    ("/api/", 4),
    ("/handlers/", 4),
    ("/components/", 2),
    ("/ui/", 2),
    ("README", 1),
    (".md", 1),
]


@dataclass
class QualityRecord:
    event_id: str
    first_pass_tests_passed: bool | None = None
    final_tests_passed: bool | None = None
    human_accepted: bool | None = None
    rework_required: bool | None = None
    rollback_required: bool | None = None
    defect_escaped: bool | None = None
    files_changed: int = 0
    blast_radius: float = 0.0

    def as_row(self) -> dict[str, object]:
        def _b(x): return None if x is None else int(bool(x))
        return {
            "event_id": self.event_id,
            "first_pass_tests_passed": _b(self.first_pass_tests_passed),
            "final_tests_passed": _b(self.final_tests_passed),
            "human_accepted": _b(self.human_accepted),
            "rework_required": _b(self.rework_required),
            "rollback_required": _b(self.rollback_required),
            "defect_escaped": _b(self.defect_escaped),
            "files_changed": self.files_changed,
            "blast_radius": self.blast_radius,
        }


def blast_radius(changed_files: list[str],
                 risk_weights: list[tuple[str, int]] | None = None) -> float:
    """Sum risk weights across changed files. Lower = safer."""
    weights = risk_weights or DEFAULT_RISK_WEIGHTS
    total = 0.0
    for path in changed_files:
        for needle, w in weights:
            if needle in path:
                total += w
                break
        else:
            total += 1  # default unknown-file weight
    return total


def record(store: IndexStore, q: QualityRecord) -> None:
    store.upsert_quality(q.as_row())
