"""Walk a repo and produce the RepoDNA index."""
from __future__ import annotations

import hashlib
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .language_detector import detect_language
from .secret_detector import is_sensitive_path
from .test_detector import detect_test_commands, looks_like_test_file

DEFAULT_IGNORE_DIRS = {
    ".git", ".hg", ".svn",
    "node_modules", ".venv", "venv", "env",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "dist", "build", "target", ".next", ".turbo",
    ".idea", ".vscode", ".DS_Store",
    ".wattclaw",
}

ENTRYPOINT_FILENAMES = {
    "main.py", "app.py", "manage.py", "server.py", "wsgi.py", "asgi.py",
    "main.go", "main.rs",
    "index.js", "index.ts", "main.ts", "main.js", "server.ts", "server.js",
    "Dockerfile",
}

# Skip files larger than this (bytes); they're almost never source.
DEFAULT_MAX_FILE_BYTES = 2_000_000


@dataclass
class FileRecord:
    path: str
    language: str | None
    size_bytes: int
    loc: int
    is_test: bool
    is_entrypoint: bool
    is_sensitive: bool
    sha1: str

    def as_row(self) -> dict[str, object]:
        return {
            "path": self.path,
            "language": self.language,
            "size_bytes": self.size_bytes,
            "loc": self.loc,
            "is_test": int(self.is_test),
            "is_entrypoint": int(self.is_entrypoint),
            "is_sensitive": int(self.is_sensitive),
            "sha1": self.sha1,
        }


def _iter_files(root: Path, ignore_dirs: set[str]) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ignore_dirs]
        for fn in filenames:
            yield Path(dirpath) / fn


def _count_loc(path: Path, max_bytes: int) -> tuple[int, str]:
    """Return (loc, sha1). Reads up to max_bytes for sha1, full file for line count."""
    h = hashlib.sha1()
    loc = 0
    try:
        with path.open("rb") as f:
            chunk = f.read(max_bytes)
            h.update(chunk)
            loc = chunk.count(b"\n")
            # If file might be larger, finish hash + line count without loading whole thing.
            while True:
                more = f.read(max_bytes)
                if not more:
                    break
                h.update(more)
                loc += more.count(b"\n")
    except OSError:
        return 0, ""
    return loc, h.hexdigest()


def scan_repo(
    repo_root: str | Path,
    ignore_dirs: set[str] | None = None,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> dict[str, object]:
    """Scan a repo and return a summary + file list. Pure function, no IO writes."""
    root = Path(repo_root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Repo root not found: {root}")

    ignore = (ignore_dirs or set()) | DEFAULT_IGNORE_DIRS
    files: list[FileRecord] = []
    lang_counter: Counter[str] = Counter()

    for fp in _iter_files(root, ignore):
        try:
            st = fp.stat()
        except OSError:
            continue
        rel = str(fp.relative_to(root))
        if st.st_size > max_file_bytes:
            # Record metadata without hashing/line-counting massive files.
            sha1 = ""
            loc = 0
        else:
            loc, sha1 = _count_loc(fp, max_file_bytes)

        lang = detect_language(rel)
        sensitive = is_sensitive_path(rel)
        is_test = looks_like_test_file(rel)
        is_entry = fp.name in ENTRYPOINT_FILENAMES

        files.append(FileRecord(
            path=rel,
            language=lang,
            size_bytes=st.st_size,
            loc=loc,
            is_test=is_test,
            is_entrypoint=is_entry,
            is_sensitive=sensitive,
            sha1=sha1,
        ))
        if lang:
            lang_counter[lang] += 1

    test_commands = detect_test_commands(root)
    entrypoints = sorted(f.path for f in files if f.is_entrypoint)
    risk_files = sorted(f.path for f in files if f.is_sensitive)

    summary = {
        "repo": root.name,
        "root": str(root),
        "file_count": len(files),
        "languages": [lang for lang, _ in lang_counter.most_common()],
        "language_counts": dict(lang_counter),
        "entrypoints": entrypoints,
        "test_commands": test_commands,
        "risk_files": risk_files,
    }
    return {"summary": summary, "files": [f.as_row() for f in files]}
