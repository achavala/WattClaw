from pathlib import Path

from wattclaw.scanner.dep_graph import extract_edges
from wattclaw.scanner.repo_scanner import scan_repo


def test_go_in_module_imports_resolve(tmp_path: Path):
    (tmp_path / "go.mod").write_text("module example.com/myapp\n\ngo 1.22\n")
    (tmp_path / "cmd").mkdir()
    (tmp_path / "cmd" / "main.go").write_text(
        'package main\n\n'
        'import (\n'
        '    "fmt"\n'
        '    "example.com/myapp/internal/lib"\n'
        ')\n\n'
        'func main() { fmt.Println(lib.Hello()) }\n'
    )
    (tmp_path / "internal").mkdir()
    (tmp_path / "internal" / "lib").mkdir()
    (tmp_path / "internal" / "lib" / "lib.go").write_text(
        'package lib\nfunc Hello() string { return "hi" }\n'
    )
    files = scan_repo(tmp_path)["files"]
    edges = extract_edges(tmp_path, files)
    pairs = {(e["src_file"], e["dst_file"]) for e in edges}
    assert ("cmd/main.go", "internal/lib/lib.go") in pairs


def test_rust_use_resolves_to_crate_module(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.rs").write_text(
        "mod helpers;\nuse crate::helpers::greet;\nfn main() { greet(); }\n"
    )
    (tmp_path / "src" / "helpers.rs").write_text(
        "pub fn greet() {}\n"
    )
    (tmp_path / "Cargo.toml").write_text("[package]\nname=\"x\"\nversion=\"0.1.0\"\n")
    files = scan_repo(tmp_path)["files"]
    edges = extract_edges(tmp_path, files)
    pairs = {(e["src_file"], e["dst_file"]) for e in edges}
    # mod helpers; declaration → src/helpers.rs
    assert ("src/main.rs", "src/helpers.rs") in pairs
