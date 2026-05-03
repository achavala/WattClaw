"""Assemble a compressed context packet for a task."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .relevance_engine import FileScore, pick_files
from .token_estimator import estimate_tokens


@dataclass
class ContextPacket:
    task: str
    repo_root: str
    selected: list[dict]            # [{path, score, reasons, text}]
    architecture_summary: str
    test_commands: list[str]
    prompt_tokens: int
    baseline_tokens: int            # tokens of the "naive" version: full repo
    files_total: int

    @property
    def files_used(self) -> int:
        return len(self.selected)

    @property
    def compression_ratio(self) -> float:
        if self.baseline_tokens == 0:
            return 0.0
        return 1.0 - (self.prompt_tokens / self.baseline_tokens)

    def render_prompt(self) -> str:
        parts = [
            f"# Task\n{self.task}\n",
            f"# Repo summary\n{self.architecture_summary}\n",
        ]
        if self.test_commands:
            parts.append("# Test commands\n" + "\n".join(f"- {c}" for c in self.test_commands) + "\n")
        parts.append("# Selected files\n")
        for sel in self.selected:
            parts.append(f"\n## {sel['path']}\n```\n{sel['text']}\n```\n")
        return "\n".join(parts)


def _read_text(root: Path, rel: str, max_bytes: int) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8", errors="ignore")[:max_bytes]
    except OSError:
        return ""


def build_packet(
    task: str,
    summary: dict,
    files: list[dict],
    repo_root: str | Path,
    *,
    max_files: int = 8,
    max_bytes_per_file: int = 16_000,
    edges: list[dict[str, str]] | None = None,
    redact_secrets: bool = True,
) -> ContextPacket:
    root = Path(repo_root).resolve()

    scored = pick_files(task, files, root, max_files=max_files, edges=edges)
    selected: list[dict] = []
    for s in scored:
        text = _read_text(root, s.path, max_bytes_per_file)
        if not text:
            continue
        if redact_secrets:
            from ..scanner.redactor import redact
            text, _redacted = redact(text)
        selected.append({
            "path": s.path,
            "score": s.score,
            "reasons": s.reasons,
            "text": text,
        })

    arch_summary = _arch_summary(summary)
    test_cmds = [t["command"] for t in summary.get("test_commands", [])]

    # baseline = whole repo content tokens (cheap upper bound: read text-likely files)
    baseline_tokens = _baseline_tokens(root, files)

    rendered = ContextPacket(
        task=task,
        repo_root=str(root),
        selected=selected,
        architecture_summary=arch_summary,
        test_commands=test_cmds,
        prompt_tokens=0,
        baseline_tokens=baseline_tokens,
        files_total=len(files),
    )
    rendered.prompt_tokens = estimate_tokens(rendered.render_prompt())
    return rendered


def _arch_summary(summary: dict) -> str:
    langs = ", ".join(summary.get("languages", [])[:6]) or "unknown"
    entries = summary.get("entrypoints", [])[:6]
    entries_s = ", ".join(entries) if entries else "none detected"
    return (
        f"Repo: {summary.get('repo','?')}. "
        f"{summary.get('file_count',0)} files. "
        f"Languages: {langs}. "
        f"Entrypoints: {entries_s}."
    )


# Likely-text languages used to estimate "naive full-repo prompt" tokens.
_TEXT_LANGS = {
    "python", "typescript", "javascript", "go", "rust", "java", "kotlin",
    "ruby", "php", "csharp", "c", "cpp", "swift", "shell", "sql",
    "html", "css", "markdown", "json", "yaml", "toml", "ini",
}


def _baseline_tokens(root: Path, files: Iterable[dict]) -> int:
    total = 0
    for f in files:
        if f.get("is_sensitive"):
            continue
        if f.get("language") not in _TEXT_LANGS:
            continue
        # estimate via size_bytes / 4 chars-per-token; avoid re-reading
        size = int(f.get("size_bytes") or 0)
        if size <= 0:
            continue
        total += max(1, size // 4)
    return total
