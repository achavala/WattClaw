"""HTTP smart-plug adapters: generic, Tasmota, Shelly Gen2, ESPHome.

Tasmota and Shelly expose energy counters out of the box; customers point us
at the right URL + auth (if needed). For plugs without history, use
SamplingAggregator to integrate watt readings over time into kWh.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime

import httpx


def _walk_dotted(obj, path: str) -> float:
    cur = obj
    for part in path.lstrip("$").lstrip(".").split("."):
        if not part:
            continue
        if isinstance(cur, dict):
            cur = cur[part]
        elif isinstance(cur, list):
            cur = cur[int(part)]
        else:
            raise KeyError(part)
    return float(cur)


@dataclass
class HttpSmartPlug:
    """Generic plug with a JSON 'current watts' endpoint."""
    name: str
    url: str
    watts_jsonpath: str = "$.power"
    timeout_s: float = 2.0

    def read_watts(self) -> float:
        r = httpx.get(self.url, timeout=self.timeout_s)
        r.raise_for_status()
        return _walk_dotted(r.json(), self.watts_jsonpath)

    def cumulative_kwh(self, start: datetime, end: datetime) -> float:
        # Generic plug: no history. Use SamplingAggregator if you need it.
        return 0.0


@dataclass
class TasmotaPlug:
    """Tasmota firmware plug. Calls `/cm?cmnd=Status%208`.

    Tasmota's Status 8 reports `StatusSNS.ENERGY.Power` (W) and
    `ENERGY.Total` (kWh, lifetime). For period totals we read Total
    at start and end of the window.
    """
    name: str
    host: str            # e.g. "http://192.168.1.42"
    timeout_s: float = 2.0

    def _status8(self) -> dict:
        r = httpx.get(f"{self.host}/cm",
                      params={"cmnd": "Status 8"}, timeout=self.timeout_s)
        r.raise_for_status()
        return r.json()

    def read_watts(self) -> float:
        d = self._status8()
        return float(d["StatusSNS"]["ENERGY"]["Power"])

    def cumulative_kwh(self, start: datetime, end: datetime) -> float:
        # For real period totals, customers persist `Total` at known timestamps.
        # We expose the *lifetime* total — caller subtracts a previous reading.
        return float(self._status8()["StatusSNS"]["ENERGY"]["Total"])


@dataclass
class ShellyGen2Plug:
    """Shelly Plug Gen2: `/rpc/Switch.GetStatus?id=0`."""
    name: str
    host: str
    timeout_s: float = 2.0

    def _status(self) -> dict:
        r = httpx.get(f"{self.host}/rpc/Switch.GetStatus",
                      params={"id": 0}, timeout=self.timeout_s)
        r.raise_for_status()
        return r.json()

    def read_watts(self) -> float:
        return float(self._status().get("apower") or 0.0)

    def cumulative_kwh(self, start: datetime, end: datetime) -> float:
        # `aenergy.total` is Wh lifetime; convert to kWh.
        s = self._status()
        wh = float((s.get("aenergy") or {}).get("total") or 0.0)
        return wh / 1000.0


@dataclass
class SamplingAggregator:
    """Wrap any plug; integrate watts over time into kWh.

    Use when your plug exposes only instantaneous power. Call .start() at the
    start of the window and .stop() at the end; kWh is the trapezoidal integral.
    """
    plug: object                                   # any HttpSmartPlug-like
    interval_s: float = 5.0
    _samples: list[tuple[float, float]] = field(default_factory=list)  # (t, watts)
    _stop: bool = False
    _thread: threading.Thread | None = None

    def _loop(self) -> None:
        while not self._stop:
            try:
                w = self.plug.read_watts()
                self._samples.append((time.monotonic(), w))
            except Exception:
                pass
            time.sleep(self.interval_s)

    def start(self) -> None:
        self._stop = False
        self._samples = []
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> float:
        """Stop sampling, return kWh consumed since start()."""
        self._stop = True
        if self._thread is not None:
            self._thread.join(timeout=self.interval_s + 1.0)
        if len(self._samples) < 2:
            return 0.0
        joules = 0.0
        for (t1, w1), (t2, w2) in zip(self._samples, self._samples[1:]):
            joules += 0.5 * (w1 + w2) * (t2 - t1)
        return joules / 3_600_000.0
