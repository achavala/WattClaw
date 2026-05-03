"""Map file paths to language identifiers by extension."""
from __future__ import annotations

from pathlib import Path

EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".swift": "swift",
    ".m": "objc",
    ".mm": "objc",
    ".sh": "shell",
    ".bash": "shell",
    ".zsh": "shell",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".scss": "css",
    ".md": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".dockerfile": "docker",
}

FILENAME_TO_LANG: dict[str, str] = {
    "Dockerfile": "docker",
    "Makefile": "make",
    "Procfile": "procfile",
    "Gemfile": "ruby",
    "Rakefile": "ruby",
}


def detect_language(path: str | Path) -> str | None:
    p = Path(path)
    if p.name in FILENAME_TO_LANG:
        return FILENAME_TO_LANG[p.name]
    return EXT_TO_LANG.get(p.suffix.lower())
