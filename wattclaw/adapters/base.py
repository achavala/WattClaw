"""Pluggable adapter Protocols for energy/carbon ingestion from external systems.

WattClaw's own estimates are conservative. When a customer has authoritative
data — a smart plug, a cloud carbon dashboard — they implement one of these
adapters and we surface their numbers (with the right proof label) in the
evidence packet.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable, Protocol


class SmartPlugAdapter(Protocol):
    """Read instantaneous wall-power for the dev machine."""

    name: str

    def read_watts(self) -> float:
        """Current draw in watts. Should not block more than a second."""

    def cumulative_kwh(self, start: datetime, end: datetime) -> float:
        """Total kWh consumed in [start, end]."""


class CloudCarbonAdapter(Protocol):
    """Read provider-reported carbon/energy data for the customer's account."""

    name: str

    def emissions_for_period(
        self, start: datetime, end: datetime,
    ) -> Iterable[dict]:
        """Yield per-service or per-region emissions records."""
