"""Pick the minimum set of files relevant to a task description.

Strategy: TF-IDF cosine similarity (deterministic, no embeddings) + path-name
match + small bonuses for entrypoints + dep-graph neighbor expansion.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .tfidf import TfidfIndex

# Words too common to use as relevance signal.
STOP_WORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "be", "this", "that", "it", "by", "from", "as", "at",
    "fix", "bug", "issue", "error", "problem", "make", "add", "update",
    "change", "remove", "refactor", "code", "file", "files", "function",
    "method", "class", "test", "tests", "please", "should", "could",
}

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for w in WORD_RE.findall(text):
        lw = w.lower()
        if lw not in STOP_WORDS and not lw.isdigit():
            out.add(lw)
            # split snake_case
            for part in lw.split("_"):
                if len(part) >= 3 and part not in STOP_WORDS:
                    out.add(part)
    # split CamelCase
    for w in WORD_RE.findall(text):
        for part in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", w):
            lp = part.lower()
            if len(lp) >= 3 and lp not in STOP_WORDS:
                out.add(lp)
    return out


@dataclass
class FileScore:
    path: str
    score: float
    reasons: list[str]


def _path_tokens(path: str) -> set[str]:
    bare = Path(path).with_suffix("").as_posix()
    pieces = re.split(r"[/_\-.]", bare)
    return {p.lower() for p in pieces if len(p) >= 3 and p.lower() not in STOP_WORDS}


def score_files(
    task: str,
    files: Iterable[dict],
    repo_root: str | Path,
    *,
    sample_bytes: int = 8_000,
    edges: list[dict[str, str]] | None = None,
    use_tfidf: bool = True,
) -> list[FileScore]:
    """Score every (non-sensitive) file by relevance to the task description.

    Combines:
      - path-name overlap (cheap, very strong signal)
      - TF-IDF cosine similarity over file content
      - entrypoint bonus
      - dep-graph neighbor bonus (files imported by/importing the top hit)
    """
    files = list(files)
    root = Path(repo_root)
    task_tokens = _tokens(task)
    if not task_tokens:
        return []

    tfidf_scores: dict[str, float] = {}
    if use_tfidf:
        index = TfidfIndex.build(root, files)
        tfidf_scores = index.score(task)

    scored: list[FileScore] = []
    for f in files:
        if f.get("is_sensitive"):
            continue
        path = f["path"]
        reasons: list[str] = []
        score = 0.0

        ptoks = _path_tokens(path)
        path_overlap = task_tokens & ptoks
        if path_overlap:
            score += 3.0 * len(path_overlap)
            reasons.append(f"path matches {sorted(path_overlap)}")

        tf = tfidf_scores.get(path, 0.0)
        if tf > 0:
            score += 5.0 * tf  # tf is in [0,1]; weight comparably to path overlap
            reasons.append(f"tfidf={tf:.3f}")

        if f.get("is_entrypoint") and score > 0:
            score += 0.5
            reasons.append("entrypoint")

        if score > 0:
            scored.append(FileScore(path=path, score=score, reasons=reasons))

    scored.sort(key=lambda x: x.score, reverse=True)

    # Dep-graph expansion: add immediate neighbors of the top hit at half its score.
    if edges and scored:
        from ..scanner.dep_graph import neighbors
        top = scored[0]
        existing = {s.path for s in scored}
        for n in sorted(neighbors(edges, top.path, depth=1)):
            if n in existing:
                continue
            scored.append(FileScore(
                path=n, score=top.score * 0.5, reasons=[f"dep-neighbor of {top.path}"],
            ))
        scored.sort(key=lambda x: x.score, reverse=True)

    return scored


def pick_files(
    task: str,
    files: Iterable[dict],
    repo_root: str | Path,
    *,
    max_files: int = 8,
    min_score: float = 0.5,
    edges: list[dict[str, str]] | None = None,
) -> list[FileScore]:
    return [
        s for s in score_files(task, files, repo_root, edges=edges)
        if s.score >= min_score
    ][:max_files]
