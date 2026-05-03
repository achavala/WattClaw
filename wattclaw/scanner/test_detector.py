"""Detect test runners and test files in a repo."""
from __future__ import annotations

import json
import re
from pathlib import Path

# (marker_path, framework, command)
PYTHON_MARKERS = [
    ("pyproject.toml", "pytest", "pytest"),
    ("pytest.ini", "pytest", "pytest"),
    ("tox.ini", "tox", "tox"),
    ("setup.cfg", "pytest", "pytest"),
]

NODE_MARKERS = [
    ("package.json", "npm-test", "npm test"),
]

OTHER_MARKERS = [
    ("Cargo.toml", "cargo", "cargo test"),
    ("go.mod", "go", "go test ./..."),
    ("Gemfile", "rspec", "bundle exec rspec"),
    ("pom.xml", "maven", "mvn test"),
    ("build.gradle", "gradle", "./gradlew test"),
]


def detect_test_commands(repo_root: str | Path) -> list[dict[str, str]]:
    root = Path(repo_root)
    out: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(framework: str, command: str) -> None:
        key = f"{framework}::{command}"
        if key not in seen:
            out.append({"framework": framework, "command": command})
            seen.add(key)

    for marker, framework, command in PYTHON_MARKERS + OTHER_MARKERS:
        if (root / marker).exists():
            add(framework, command)

    pkg = root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text())
            scripts = data.get("scripts") or {}
            if "test" in scripts:
                add("npm-test", "npm test")
            for name in ("lint", "typecheck", "tsc"):
                if name in scripts:
                    add(f"npm-{name}", f"npm run {name}")
        except (OSError, json.JSONDecodeError):
            add("npm-test", "npm test")

    return out


def detect_lint_commands(repo_root: str | Path) -> list[dict[str, str]]:
    """Detect lint/typecheck commands the repo can run."""
    root = Path(repo_root)
    out: list[dict[str, str]] = []

    if (root / "pyproject.toml").exists() or (root / "ruff.toml").exists():
        out.append({"framework": "ruff", "command": "ruff check ."})
    if (root / ".eslintrc.json").exists() or (root / ".eslintrc.js").exists() \
            or (root / "eslint.config.js").exists():
        out.append({"framework": "eslint", "command": "npx eslint ."})
    if (root / "tsconfig.json").exists():
        out.append({"framework": "tsc", "command": "npx tsc --noEmit"})
    if (root / "Cargo.toml").exists():
        out.append({"framework": "clippy", "command": "cargo clippy --quiet"})
    if (root / "go.mod").exists():
        out.append({"framework": "go-vet", "command": "go vet ./..."})
        if (root / ".golangci.yml").exists() or (root / ".golangci.yaml").exists():
            out.append({"framework": "golangci-lint", "command": "golangci-lint run"})
    if (root / "Makefile").exists():
        try:
            mk = (root / "Makefile").read_text(errors="ignore")
            if re.search(r"^lint:", mk, re.M):
                out.append({"framework": "make-lint", "command": "make lint"})
        except OSError:
            pass
    return out


def looks_like_test_file(path: str | Path) -> bool:
    name = Path(path).name.lower()
    parts = {p.lower() for p in Path(path).parts}
    if "tests" in parts or "test" in parts or "__tests__" in parts:
        return True
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    if name.endswith((".test.ts", ".test.tsx", ".test.js", ".test.jsx",
                      ".spec.ts", ".spec.js", ".spec.tsx", ".spec.jsx")):
        return True
    return False
