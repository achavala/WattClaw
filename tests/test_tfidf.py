from pathlib import Path

from wattclaw.context.tfidf import TfidfIndex
from wattclaw.scanner.repo_scanner import scan_repo


def test_tfidf_ranks_relevant_file_higher(tmp_path: Path):
    (tmp_path / "router.py").write_text(
        "def route(task):\n    if task.frontier:\n        return 'opus'\n"
    )
    (tmp_path / "unrelated.py").write_text(
        "def add(a, b):\n    return a + b\n"
    )
    res = scan_repo(tmp_path)
    idx = TfidfIndex.build(tmp_path, res["files"])
    scores = idx.score("how does the router pick a frontier model")
    assert scores
    top = max(scores, key=scores.get)
    assert top == "router.py"


def test_empty_query_returns_empty(tmp_path: Path):
    (tmp_path / "x.py").write_text("def x(): pass\n")
    res = scan_repo(tmp_path)
    idx = TfidfIndex.build(tmp_path, res["files"])
    assert idx.score("the and of") in ({}, {})
