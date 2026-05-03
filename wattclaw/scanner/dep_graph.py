"""Lightweight import-based dependency graph.

Tries tree-sitter first when available; falls back to regex extraction. Output
is a list of (src_file, dst_file, kind) edges that the SQLite store persists
in the `dependencies` table.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

PY_IMPORT = re.compile(r"^\s*(?:from\s+([\w\.]+)\s+import|import\s+([\w\.]+))", re.M)
JS_IMPORT = re.compile(
    r"""(?:^|\s)
        (?:import\s+(?:[\w*{},\s]+\s+from\s+)?|require\s*\()
        ['"]([^'"]+)['"]""",
    re.M | re.X,
)
GO_IMPORT = re.compile(r'^\s*(?:import\s+)?"([^"]+)"', re.M)
RUST_USE = re.compile(r"^\s*use\s+([\w:]+)", re.M)


def _ext_to_lang(path: str) -> str | None:
    p = Path(path)
    if p.suffix == ".py":
        return "python"
    if p.suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        return "js"
    if p.suffix == ".go":
        return "go"
    if p.suffix == ".rs":
        return "rust"
    return None


GO_IMPORT_BLOCK = re.compile(r'import\s*\(([^)]+)\)', re.M)
GO_IMPORT_LINE = re.compile(r'^\s*(?:[a-zA-Z_][\w]*\s+)?"([^"]+)"', re.M)
GO_SINGLE_IMPORT = re.compile(r'^\s*import\s+(?:[a-zA-Z_][\w]*\s+)?"([^"]+)"', re.M)

RUST_USE_PATH = re.compile(r"^\s*(?:pub\s+)?use\s+([\w:]+)", re.M)
RUST_MOD_DECL = re.compile(r"^\s*(?:pub\s+)?mod\s+(\w+)\s*;", re.M)


def _go_module_root(repo_root: Path) -> str | None:
    gomod = repo_root / "go.mod"
    if not gomod.exists():
        return None
    for line in gomod.read_text(errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("module "):
            return line[len("module "):].strip()
    return None


def _go_import_to_path(import_path: str, module_root: str | None,
                       all_paths: set[str]) -> str | None:
    """Resolve a Go import path to a directory's first .go file when in-module."""
    if not module_root or not import_path.startswith(module_root):
        return None
    rel_dir = import_path[len(module_root):].lstrip("/")
    if not rel_dir:
        return None
    # Find any .go file under rel_dir/
    candidates = sorted(p for p in all_paths
                        if p.startswith(f"{rel_dir}/") and p.endswith(".go")
                        and not p.endswith("_test.go"))
    if candidates:
        return candidates[0]
    direct = f"{rel_dir}.go"
    return direct if direct in all_paths else None


def _rust_path_to_file(use_path: str, src: str, all_paths: set[str]) -> str | None:
    """Resolve `crate::foo::bar` to `src/foo/bar.rs` or similar."""
    if not use_path.startswith(("crate", "self", "super")):
        return None
    parts = use_path.split("::")
    parts = parts[1:]                           # drop crate/self/super
    if not parts:
        return None
    # Drop trailing identifier (the imported symbol).
    if len(parts) > 1:
        parts = parts[:-1]
    base = "src/" + "/".join(parts)
    for cand in (f"{base}.rs", f"{base}/mod.rs", f"{base}/lib.rs"):
        if cand in all_paths:
            return cand
    # Sibling-module: `use super::foo::bar` etc.
    src_dir = Path(src).parent.as_posix()
    sibling = f"{src_dir}/{'/'.join(parts)}.rs"
    return sibling if sibling in all_paths else None


def _read(repo_root: Path, rel: str, max_bytes: int = 200_000) -> str:
    try:
        return (repo_root / rel).read_text(encoding="utf-8", errors="ignore")[:max_bytes]
    except OSError:
        return ""


def _python_module_to_path(module: str, all_paths: set[str]) -> str | None:
    """Resolve `pkg.sub.mod` to `pkg/sub/mod.py` or `pkg/sub/mod/__init__.py` if present."""
    # Try absolute candidates first.
    base = module.replace(".", "/")
    for candidate in (f"{base}.py", f"{base}/__init__.py"):
        if candidate in all_paths:
            return candidate
    # Try last-segment match anywhere (handles `from foo import bar`).
    last = module.split(".")[-1]
    for p in all_paths:
        if p.endswith(f"/{last}.py") or p == f"{last}.py":
            return p
    return None


def _js_specifier_to_path(spec: str, src: str, all_paths: set[str]) -> str | None:
    if not (spec.startswith(".") or spec.startswith("/")):
        return None  # third-party
    base = (Path(src).parent / spec).as_posix()
    for ext in ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js"):
        cand = base + ext
        # Normalize ./foo → foo
        cand = cand.replace("./", "")
        if cand in all_paths:
            return cand
    return None


def extract_edges(
    repo_root: str | Path, files: Iterable[dict],
    *, use_treesitter: bool | None = None,
) -> list[dict[str, str]]:
    """Return [{src_file, dst_file, kind}] edges across the given file list.

    When `use_treesitter` is True (or None and tree-sitter is importable), uses
    AST parsing for Python; otherwise falls back to regex. Go/Rust always use
    the path-based resolvers below.
    """
    root = Path(repo_root)
    all_paths = {f["path"] for f in files}
    edges: list[dict[str, str]] = []
    module_root = _go_module_root(root)

    ts = _maybe_treesitter() if use_treesitter is not False else None

    for f in files:
        path = f["path"]
        lang = _ext_to_lang(path)
        if not lang:
            continue
        text = _read(root, path)
        if not text:
            continue

        if lang == "python":
            modules = (
                ts.python_imports(text) if ts else
                [m.group(1) or m.group(2) for m in PY_IMPORT.finditer(text)]
            )
            for module in modules:
                if not module:
                    continue
                dst = _python_module_to_path(module, all_paths)
                if dst and dst != path:
                    edges.append({"src_file": path, "dst_file": dst, "kind": "import"})
        elif lang == "js":
            for m in JS_IMPORT.finditer(text):
                dst = _js_specifier_to_path(m.group(1), path, all_paths)
                if dst and dst != path:
                    edges.append({"src_file": path, "dst_file": dst, "kind": "import"})
        elif lang == "go":
            specs: list[str] = []
            for m in GO_IMPORT_BLOCK.finditer(text):
                specs += GO_IMPORT_LINE.findall(m.group(1))
            specs += GO_SINGLE_IMPORT.findall(text)
            for spec in specs:
                dst = _go_import_to_path(spec, module_root, all_paths)
                if dst and dst != path:
                    edges.append({"src_file": path, "dst_file": dst, "kind": "import"})
        elif lang == "rust":
            for m in RUST_USE_PATH.finditer(text):
                dst = _rust_path_to_file(m.group(1), path, all_paths)
                if dst and dst != path:
                    edges.append({"src_file": path, "dst_file": dst, "kind": "use"})
            for m in RUST_MOD_DECL.finditer(text):
                modname = m.group(1)
                src_dir = Path(path).parent.as_posix()
                for cand in (
                    f"{src_dir}/{modname}.rs",
                    f"{src_dir}/{modname}/mod.rs",
                ):
                    if cand in all_paths and cand != path:
                        edges.append({"src_file": path, "dst_file": cand, "kind": "mod"})
                        break

    # Deduplicate.
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, str]] = []
    for e in edges:
        key = (e["src_file"], e["dst_file"], e["kind"])
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


# ---- Optional tree-sitter backend ----

class _TreeSitterBackend:
    def __init__(self, parser, lang_py):
        self._parser = parser
        self._lang_py = lang_py

    def python_imports(self, source: str) -> list[str]:
        self._parser.set_language(self._lang_py)
        tree = self._parser.parse(source.encode("utf-8"))
        out: list[str] = []
        cursor = tree.walk()

        def walk(node):
            if node.type == "import_statement":
                for child in node.children:
                    if child.type == "dotted_name":
                        out.append(source[child.start_byte:child.end_byte])
            elif node.type == "import_from_statement":
                for child in node.children:
                    if child.type in ("dotted_name", "relative_import"):
                        out.append(source[child.start_byte:child.end_byte].lstrip("."))
                        break
            for child in node.children:
                walk(child)

        walk(tree.root_node)
        return out


def _maybe_treesitter() -> "_TreeSitterBackend | None":
    try:
        from tree_sitter import Parser  # type: ignore
        from tree_sitter_languages import get_language  # type: ignore
    except Exception:
        return None
    try:
        parser = Parser()
        return _TreeSitterBackend(parser, get_language("python"))
    except Exception:
        return None


def neighbors(edges: list[dict[str, str]], path: str, depth: int = 1) -> set[str]:
    """BFS expand from `path` up to `depth` hops in either direction."""
    by_src: dict[str, set[str]] = {}
    by_dst: dict[str, set[str]] = {}
    for e in edges:
        by_src.setdefault(e["src_file"], set()).add(e["dst_file"])
        by_dst.setdefault(e["dst_file"], set()).add(e["src_file"])
    frontier = {path}
    visited = {path}
    for _ in range(max(0, depth)):
        nxt: set[str] = set()
        for n in frontier:
            nxt |= by_src.get(n, set()) | by_dst.get(n, set())
        nxt -= visited
        if not nxt:
            break
        visited |= nxt
        frontier = nxt
    return visited - {path}
