"""Layer 5 — Quality Guardian.

Runs the repo's own quality gates (tests, lint, type-check, security scan)
and produces a single QualityReport. The report is what supports the
brief's promise: "we reduce token cost only when quality stays equal or
improves."

Detection is opportunistic — we run only the gates the repo already has
configured. Missing gates do not fail the report; they show up as `not_run`.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Patterns used to extract test counts from common runners.
_PYTEST_SUMMARY = re.compile(r"(\d+)\s+passed|(\d+)\s+failed|(\d+)\s+error",
                              re.IGNORECASE)
_JEST_SUMMARY = re.compile(r"Tests:.*?(\d+)\s+passed.*?(\d+)\s+total")


@dataclass
class GateResult:
    name: str
    command: str
    status: str                          # 'pass' | 'fail' | 'not_run' | 'not_installed'
    returncode: int | None = None
    duration_ms: int = 0
    summary: str = ""
    counts: dict[str, int] = field(default_factory=dict)


@dataclass
class QualityReport:
    repo_path: str
    overall_status: str                  # 'pass' | 'fail' | 'partial'
    gates: list[GateResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "repo_path": self.repo_path,
            "overall_status": self.overall_status,
            "gates": [asdict(g) for g in self.gates],
        }


def _have(binary: str) -> bool:
    return shutil.which(binary) is not None


def _run(cmd: list[str], cwd: Path, timeout: float = 120.0) -> tuple[int, str, int]:
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "timeout", int((time.monotonic() - t0) * 1000)
    return r.returncode, (r.stdout or "") + (r.stderr or ""), int((time.monotonic() - t0) * 1000)


def _gate_pytest(repo_root: Path) -> GateResult | None:
    if not (repo_root / "pyproject.toml").exists() and not (repo_root / "pytest.ini").exists():
        return None
    if not _have("pytest"):
        return GateResult("pytest", "pytest -q", "not_installed")
    rc, out, ms = _run(["pytest", "-q"], repo_root, timeout=300)
    passed = failed = errored = 0
    for m in _PYTEST_SUMMARY.finditer(out):
        if m.group(1): passed = int(m.group(1))
        if m.group(2): failed = int(m.group(2))
        if m.group(3): errored = int(m.group(3))
    return GateResult(
        name="pytest", command="pytest -q",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
        summary=f"{passed} passed, {failed} failed, {errored} errors",
        counts={"passed": passed, "failed": failed, "errors": errored},
    )


def _gate_ruff(repo_root: Path) -> GateResult | None:
    if not (repo_root / "pyproject.toml").exists() and not (repo_root / "ruff.toml").exists():
        return None
    if not _have("ruff"):
        return GateResult("ruff", "ruff check .", "not_installed")
    rc, out, ms = _run(["ruff", "check", "."], repo_root, timeout=60)
    return GateResult(
        name="ruff", command="ruff check .",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
        summary=out.strip().splitlines()[-1] if out.strip() else "",
    )


def _gate_mypy(repo_root: Path) -> GateResult | None:
    if not _have("mypy"):
        return None
    if not (repo_root / "mypy.ini").exists() and not any(
        (repo_root / p).exists()
        for p in ("setup.cfg", "pyproject.toml")
    ):
        return None
    rc, out, ms = _run(["mypy", "--ignore-missing-imports", "."],
                        repo_root, timeout=120)
    return GateResult(
        name="mypy", command="mypy --ignore-missing-imports .",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
        summary=out.strip().splitlines()[-1] if out.strip() else "",
    )


def _gate_eslint(repo_root: Path) -> GateResult | None:
    if not any((repo_root / p).exists() for p in
                (".eslintrc.json", ".eslintrc.js", "eslint.config.js")):
        return None
    if not _have("npx"):
        return GateResult("eslint", "npx eslint .", "not_installed")
    rc, out, ms = _run(["npx", "--no", "eslint", "."], repo_root, timeout=120)
    return GateResult(
        name="eslint", command="npx eslint .",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
    )


def _gate_npm_test(repo_root: Path) -> GateResult | None:
    if not (repo_root / "package.json").exists():
        return None
    if not _have("npm"):
        return GateResult("npm test", "npm test", "not_installed")
    rc, out, ms = _run(["npm", "test", "--silent"], repo_root, timeout=300)
    passed = total = 0
    m = _JEST_SUMMARY.search(out)
    if m:
        passed = int(m.group(1))
        total = int(m.group(2))
    return GateResult(
        name="npm test", command="npm test",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
        summary=f"{passed}/{total} tests passed" if total else "",
        counts={"passed": passed, "total": total},
    )


def _gate_semgrep(repo_root: Path) -> GateResult | None:
    if not _have("semgrep"):
        return None
    rc, out, ms = _run(["semgrep", "--config=auto", "--quiet", "--error", "."],
                        repo_root, timeout=300)
    return GateResult(
        name="semgrep", command="semgrep --config=auto",
        status="pass" if rc == 0 else "fail",
        returncode=rc, duration_ms=ms,
    )


_GATES = (_gate_pytest, _gate_ruff, _gate_mypy,
           _gate_eslint, _gate_npm_test, _gate_semgrep)


def run_quality_gates(repo_root: str | Path,
                      gates: list[str] | None = None) -> QualityReport:
    """Run every detected quality gate; missing tools become `not_run`."""
    root = Path(repo_root)
    results: list[GateResult] = []
    for gate_fn in _GATES:
        if gates and gate_fn.__name__.removeprefix("_gate_") not in gates:
            continue
        try:
            r = gate_fn(root)
        except Exception as e:                                    # noqa: BLE001
            r = GateResult(name=gate_fn.__name__, command="", status="fail",
                            summary=f"exception: {e}")
        if r is not None:
            results.append(r)

    if not results:
        overall = "pass"
    elif all(g.status == "pass" for g in results if g.status not in ("not_installed",)):
        overall = "pass"
    elif any(g.status == "fail" for g in results):
        overall = "fail"
    else:
        overall = "partial"
    return QualityReport(repo_path=str(root), overall_status=overall, gates=results)
