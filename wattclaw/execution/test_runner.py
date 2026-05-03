"""Run the repo's own test/lint commands and capture results."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CommandResult:
    command: str
    returncode: int
    stdout: str
    stderr: str
    tests_passed: int | None = None
    tests_total: int | None = None

    @property
    def success(self) -> bool:
        return self.returncode == 0


PYTEST_SUMMARY = re.compile(
    r"(?:(\d+)\s+passed)|(?:(\d+)\s+failed)|(?:(\d+)\s+error)"
)


def _parse_pytest(output: str) -> tuple[int | None, int | None]:
    passed = failed = errors = 0
    found = False
    for m in PYTEST_SUMMARY.finditer(output):
        found = True
        if m.group(1):
            passed = int(m.group(1))
        if m.group(2):
            failed = int(m.group(2))
        if m.group(3):
            errors = int(m.group(3))
    if not found:
        return None, None
    total = passed + failed + errors
    return passed, total


def run_command(command: str, cwd: str | Path, timeout: float = 600.0) -> CommandResult:
    proc = subprocess.run(
        command, shell=True, cwd=str(cwd),
        capture_output=True, text=True, timeout=timeout,
    )
    out = proc.stdout
    err = proc.stderr
    passed = total = None
    if "pytest" in command:
        passed, total = _parse_pytest(out + "\n" + err)
    return CommandResult(
        command=command,
        returncode=proc.returncode,
        stdout=out,
        stderr=err,
        tests_passed=passed,
        tests_total=total,
    )
