"""macOS `powermetrics` reader for measured local energy.

`powermetrics` requires root on macOS. We try unprivileged first; on permission
error we fall back to the duration × avg-watts estimator. Either way, the
result carries a confidence label and the assumption set.
"""
from __future__ import annotations

import platform
import re
import subprocess
import sys
import time
from dataclasses import dataclass

from .energy_estimator import (
    JOULES_PER_KWH,
    EnergyBand,
    EnergyEstimate,
    estimate_local,
)


_PACKAGE_POWER = re.compile(r"Combined Power.*?:\s*([\d.]+)\s*mW", re.IGNORECASE)
_CPU_POWER = re.compile(r"CPU Power:\s*([\d.]+)\s*mW", re.IGNORECASE)


@dataclass
class PowermetricsSample:
    avg_watts: float
    duration_s: float
    raw_lines: int
    used_powermetrics: bool


def is_supported() -> bool:
    return platform.system() == "Darwin" and sys.platform == "darwin"


def sample(duration_s: float = 5.0, interval_ms: int = 500) -> PowermetricsSample | None:
    """Run powermetrics for `duration_s` seconds and return avg package power.

    Returns None if powermetrics fails (e.g. needs sudo on this machine).
    """
    if not is_supported():
        return None
    samples = max(1, int(duration_s * 1000 / interval_ms))
    cmd = [
        "powermetrics",
        "--samplers", "cpu_power",
        "-i", str(interval_ms),
        "-n", str(samples),
        "--show-process-energy",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=duration_s + 5,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, PermissionError):
        return None
    if proc.returncode != 0:
        return None
    text = proc.stdout
    powers_mw: list[float] = []
    for m in _PACKAGE_POWER.finditer(text):
        powers_mw.append(float(m.group(1)))
    if not powers_mw:
        for m in _CPU_POWER.finditer(text):
            powers_mw.append(float(m.group(1)))
    if not powers_mw:
        return None
    avg_watts = (sum(powers_mw) / len(powers_mw)) / 1000.0
    return PowermetricsSample(
        avg_watts=avg_watts,
        duration_s=duration_s,
        raw_lines=text.count("\n"),
        used_powermetrics=True,
    )


def measure_energy(duration_s: float, *, fallback_watts: float = 30.0) -> EnergyEstimate:
    """Return an energy estimate. Uses powermetrics if available; else fallback estimate."""
    s = sample(duration_s=min(5.0, duration_s)) if is_supported() else None
    if s is None:
        est = estimate_local(duration_seconds=duration_s, avg_watts=fallback_watts,
                             confidence="low")
        est.assumptions["source"] = "fallback_estimator"
        return est
    # We sampled briefly, then extrapolate to the full duration.
    kwh = (duration_s * s.avg_watts) / JOULES_PER_KWH
    band = EnergyBand(low_kwh=kwh * 0.85, mid_kwh=kwh, high_kwh=kwh * 1.15)
    return EnergyEstimate(
        method="local_powermetrics",
        band=band,
        confidence="high",
        assumptions={
            "source": "powermetrics",
            "avg_watts": s.avg_watts,
            "duration_s": duration_s,
            "sample_window_s": s.duration_s,
        },
    )


def time_block_then_measure() -> "_ContextTimer":
    """Use as `with time_block_then_measure() as t: ...; estimate = t.estimate`."""
    return _ContextTimer()


class _ContextTimer:
    def __enter__(self) -> "_ContextTimer":
        self._start = time.monotonic()
        return self

    def __exit__(self, *exc) -> None:
        self.duration_s = time.monotonic() - self._start
        self.estimate = measure_energy(self.duration_s)
