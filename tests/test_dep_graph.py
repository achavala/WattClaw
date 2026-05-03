from pathlib import Path

from wattclaw.scanner.dep_graph import extract_edges, neighbors
from wattclaw.scanner.repo_scanner import scan_repo


def _mk(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "main.py").write_text(
        "from src.lib import helper\n"
        "from src.utils import noop\n"
        "def go():\n    return helper()\n"
    )
    (tmp_path / "src" / "lib.py").write_text(
        "from src.utils import noop\n"
        "def helper():\n    return noop()\n"
    )
    (tmp_path / "src" / "utils.py").write_text("def noop():\n    return None\n")


def test_extract_python_imports(tmp_path: Path):
    _mk(tmp_path)
    res = scan_repo(tmp_path)
    edges = extract_edges(tmp_path, res["files"])
    pairs = {(e["src_file"], e["dst_file"]) for e in edges}
    assert ("src/main.py", "src/lib.py") in pairs
    assert ("src/main.py", "src/utils.py") in pairs
    assert ("src/lib.py", "src/utils.py") in pairs


def test_neighbors_expand(tmp_path: Path):
    _mk(tmp_path)
    res = scan_repo(tmp_path)
    edges = extract_edges(tmp_path, res["files"])
    n1 = neighbors(edges, "src/main.py", depth=1)
    assert "src/lib.py" in n1
    assert "src/utils.py" in n1
    # depth=0 → no expansion
    assert neighbors(edges, "src/main.py", depth=0) == set()
