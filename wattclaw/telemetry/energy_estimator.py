"""Conservative kWh estimator with low/mid/high bands and explicit assumptions.

We never claim exact provider-side wattage. Outputs always carry:
- a band (low/mid/high)
- the assumptions used
- a confidence label
- a version stamp

Reference points (publicly available):
- NVIDIA H100 SXM TDP up to 700 W; PCIe 350-400 W. (nvidia.com/en-us/data-center/h100)
- Hyperscale data-center PUE typically 1.1-1.5.
- Inference energy depends heavily on output (decode) length;
  conservative public benchmarks suggest ~0.5-3 J per output token
  for mid-class LLMs on H100-class hardware.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .versions import ENERGY_VERSION

JOULES_PER_KWH = 3_600_000.0


# Per-token joule envelopes. These are cautious public defaults; customers
# can override via assumptions= when they have provider-reported numbers.
TOKEN_JOULES = {
    "input": {"low": 0.05, "mid": 0.20, "high": 0.50},
    "output": {"low": 0.50, "mid": 1.50, "high": 3.00},
}

PUE_DEFAULT = {"low": 1.10, "mid": 1.30, "high": 1.50}

# H100 anchor (W). SXM up to 700; we use 500 W as the "mid" effective draw,
# accounting for periods of memory-bound or idle time within a request.
H100_WATTS = {"low": 350.0, "mid": 500.0, "high": 700.0}


@dataclass
class EnergyBand:
    low_kwh: float
    mid_kwh: float
    high_kwh: float

    def as_dict(self) -> dict[str, float]:
        return {"low": self.low_kwh, "mid": self.mid_kwh, "high": self.high_kwh}


@dataclass
class EnergyEstimate:
    method: str                             # 'token' | 'h100' | 'local_powermetrics'
    band: EnergyBand
    confidence: str                         # 'low' | 'medium' | 'high'
    assumptions: dict
    version: str = field(default=ENERGY_VERSION)

    def to_row(self, event_id: str, baseline: "EnergyEstimate | None" = None) -> dict:
        b = baseline.band if baseline else EnergyBand(0, 0, 0)
        return {
            "event_id": event_id,
            "baseline_kwh_low": b.low_kwh,
            "baseline_kwh_mid": b.mid_kwh,
            "baseline_kwh_high": b.high_kwh,
            "actual_kwh_low": self.band.low_kwh,
            "actual_kwh_mid": self.band.mid_kwh,
            "actual_kwh_high": self.band.high_kwh,
            "pue_assumption": self.assumptions.get("pue_mid"),
            "joules_per_input_token": self.assumptions.get("j_input_mid"),
            "joules_per_output_token": self.assumptions.get("j_output_mid"),
            "confidence": self.confidence,
            "assumptions_json": json.dumps({
                "method": self.method,
                "version": self.version,
                **self.assumptions,
            }),
        }


def estimate_from_tokens(
    input_tokens: int,
    output_tokens: int,
    *,
    pue: dict[str, float] | None = None,
    token_joules: dict[str, dict[str, float]] | None = None,
    confidence: str = "medium",
) -> EnergyEstimate:
    """Token-based remote-energy estimate. Returns a band + the assumptions used."""
    pue = pue or PUE_DEFAULT
    tj = token_joules or TOKEN_JOULES

    def _kwh(level: str) -> float:
        j = (
            input_tokens * tj["input"][level]
            + output_tokens * tj["output"][level]
        ) * pue[level]
        return j / JOULES_PER_KWH

    band = EnergyBand(low_kwh=_kwh("low"), mid_kwh=_kwh("mid"), high_kwh=_kwh("high"))
    assumptions = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "pue_low": pue["low"], "pue_mid": pue["mid"], "pue_high": pue["high"],
        "j_input_low": tj["input"]["low"], "j_input_mid": tj["input"]["mid"],
        "j_input_high": tj["input"]["high"],
        "j_output_low": tj["output"]["low"], "j_output_mid": tj["output"]["mid"],
        "j_output_high": tj["output"]["high"],
    }
    return EnergyEstimate(
        method="token", band=band, confidence=confidence, assumptions=assumptions,
    )


def estimate_from_h100_seconds(
    gpu_seconds: float,
    gpu_count: int = 1,
    *,
    pue: dict[str, float] | None = None,
    h100_watts: dict[str, float] | None = None,
    confidence: str = "medium",
) -> EnergyEstimate:
    """H100-equivalent estimate. Useful for executive comms ('GPU-seconds avoided')."""
    pue = pue or PUE_DEFAULT
    w = h100_watts or H100_WATTS

    def _kwh(level: str) -> float:
        joules = gpu_seconds * gpu_count * w[level] * pue[level]
        return joules / JOULES_PER_KWH

    band = EnergyBand(low_kwh=_kwh("low"), mid_kwh=_kwh("mid"), high_kwh=_kwh("high"))
    assumptions = {
        "gpu_seconds": gpu_seconds,
        "gpu_count": gpu_count,
        "h100_watts_low": w["low"], "h100_watts_mid": w["mid"], "h100_watts_high": w["high"],
        "pue_low": pue["low"], "pue_mid": pue["mid"], "pue_high": pue["high"],
    }
    return EnergyEstimate(
        method="h100", band=band, confidence=confidence, assumptions=assumptions,
    )


def estimate_local(
    duration_seconds: float,
    avg_watts: float = 30.0,           # M-class Mac under load: ~25-45 W typical
    *,
    confidence: str = "medium",
) -> EnergyEstimate:
    """Cheap local estimate. Best replaced by a real powermetrics reading."""
    kwh = (duration_seconds * avg_watts) / JOULES_PER_KWH
    band = EnergyBand(low_kwh=kwh * 0.8, mid_kwh=kwh, high_kwh=kwh * 1.2)
    return EnergyEstimate(
        method="local_powermetrics",
        band=band,
        confidence=confidence,
        assumptions={"duration_s": duration_seconds, "avg_watts": avg_watts},
    )


def h100_seconds_avoided(baseline_kwh: float, actual_kwh: float,
                         h100_watts: float = 500.0, pue: float = 1.30) -> float:
    """Convert avoided kWh into 'H100-seconds avoided' for executive comms."""
    avoided_kwh = max(0.0, baseline_kwh - actual_kwh)
    avoided_joules = avoided_kwh * JOULES_PER_KWH
    return avoided_joules / (h100_watts * pue)
