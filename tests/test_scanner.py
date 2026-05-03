from pathlib import Path

from wattclaw.scanner.repo_scanner import scan_repo
from wattclaw.scanner.secret_detector import is_sensitive_path
from wattclaw.scanner.test_detector import detect_test_commands, looks_like_test_file
from wattclaw.scanner.language_detector import detect_language


def _mk_repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "src" / "lib.ts").write_text("export const x = 1;\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_main.py").write_text("def test_add():\n    assert 1 + 1 == 2\n")
    (tmp_path / ".env").write_text("SECRET=abc\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    return tmp_path


def test_language_detector():
    assert detect_language("a.py") == "python"
    assert detect_language("b.tsx") == "typescript"
    assert detect_language("Dockerfile") == "docker"
    assert detect_language("unknown.xyz") is None


def test_is_sensitive_path():
    assert is_sensitive_path(".env")
    assert is_sensitive_path("config/.env.production")
    assert is_sensitive_path("keys/server.pem")
    assert not is_sensitive_path("src/main.py")


def test_looks_like_test_file():
    assert looks_like_test_file("tests/test_a.py")
    assert looks_like_test_file("src/foo.test.ts")
    assert not looks_like_test_file("src/main.py")


def test_detect_test_commands(tmp_path: Path):
    _mk_repo(tmp_path)
    cmds = detect_test_commands(tmp_path)
    frameworks = {c["framework"] for c in cmds}
    assert "pytest" in frameworks


def test_scan_repo(tmp_path: Path):
    _mk_repo(tmp_path)
    res = scan_repo(tmp_path)
    summary = res["summary"]
    files = res["files"]

    assert summary["file_count"] == 5
    assert "python" in summary["languages"]
    assert "typescript" in summary["languages"]
    paths = {f["path"] for f in files}
    assert "src/main.py" in paths
    assert "tests/test_main.py" in paths
    # .env is flagged sensitive
    env_row = next(f for f in files if f["path"] == ".env")
    assert env_row["is_sensitive"] == 1
    # test file is flagged
    test_row = next(f for f in files if f["path"] == "tests/test_main.py")
    assert test_row["is_test"] == 1
