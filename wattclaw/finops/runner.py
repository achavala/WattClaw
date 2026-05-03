"""`wattclaw run <cmd>` — terminal-output compressor.

Runs the command, stores the raw output under `.wattclaw/evidence/`, and
prints a compressed version (driven by context_policy) to stdout for the
AI to consume. The compressed output preserves EXACT lines (assertions,
stack frames, file:line, HTTP errors) and drops noise.
"""
from __future__ import annotations

import hashlib
import shlex
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..context_policy import filter_text


@dataclass
class RunResult:
    command: str
    returncode: int
    duration_ms: int
    raw_path: str
    compressed: str
    raw_bytes: int
    compressed_bytes: int
    counts: dict

    @property
    def reduction_pct(self) -> float:
        if self.raw_bytes == 0:
            return 0.0
        return 100.0 * (1 - self.compressed_bytes / self.raw_bytes)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def run_command(
    command: str | list[str],
    *,
    repo_root: str | Path = ".",
    timeout: float = 600.0,
) -> RunResult:
    """Run, store raw output, return compressed."""
    if isinstance(command, list):
        cmd_str = " ".join(shlex.quote(p) for p in command)
        argv = command
        shell = False
    else:
        cmd_str = command
        argv = command
        shell = True

    evidence_dir = Path(repo_root) / ".wattclaw" / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    proc = subprocess.run(
        argv, shell=shell, cwd=str(repo_root),
        capture_output=True, text=True, timeout=timeout,
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    combined = (proc.stdout or "") + (proc.stderr or "")

    raw_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest()[:16]
    raw_path = evidence_dir / f"run_{_now_iso()}_{raw_hash}.log"
    raw_path.write_text(combined)

    compressed, counts = filter_text(combined)
    # Always include the command + return code header so the AI knows what ran.
    header = (
        f"$ {cmd_str}\n"
        f"# returncode={proc.returncode}  duration={elapsed_ms}ms  "
        f"raw_evidence={raw_path}\n"
    )
    compressed = header + compressed

    return RunResult(
        command=cmd_str,
        returncode=proc.returncode,
        duration_ms=elapsed_ms,
        raw_path=str(raw_path),
        compressed=compressed,
        raw_bytes=len(combined.encode("utf-8")),
        compressed_bytes=len(compressed.encode("utf-8")),
        counts=counts,
    )
