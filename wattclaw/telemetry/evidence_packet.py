"""Tamper-evident evidence packet for one coding event.

Hash inputs deterministically so two runs over the same DB rows produce the same
packet hash. Customers can re-derive the hash from the packet JSON and the same
pricing/energy version stamps.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from ..index.sqlite_store import IndexStore
from .cost_calculator import cost_for_event, token_totals_for_event
from .versions import ENERGY_VERSION, PRICING_VERSION


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_dict(row: Any) -> dict | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def _canonical_json(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def build_packet(store: IndexStore, event_id: str) -> dict:
    ev = store.get_event(event_id)
    if ev is None:
        raise KeyError(event_id)

    calls = [_row_to_dict(c) for c in store.model_calls_for_event(event_id)]
    tests = [_row_to_dict(t) for t in store.test_runs_for_event(event_id)]
    packet_ctx = _row_to_dict(store.get_context_packet(event_id))
    energy = _row_to_dict(store.get_energy_estimate(event_id))
    quality = _row_to_dict(store.get_quality(event_id))

    cost = cost_for_event(store, event_id)
    tokens = token_totals_for_event(store, event_id)

    body = {
        "event": _row_to_dict(ev),
        "tokens": tokens,
        "cost": {
            "total_usd": cost.total_cost_usd,
            "successful_usd": cost.successful_cost_usd,
            "failed_usd": cost.failed_cost_usd,
            "by_tier": cost.by_tier,
            "by_model": cost.by_model,
        },
        "model_calls": calls,
        "context_exposure": packet_ctx,
        "test_runs": tests,
        "energy_estimate": energy,
        "quality": quality,
        "proof_levels": {
            "tokens": "measured",
            "model_calls": "measured",
            "cost_usd": "calculated_from_provider_pricing",
            "tests": "measured",
            "exposure": "measured",
            "local_energy": "measured_or_estimated",
            "remote_energy": "estimated_with_confidence_band",
            "carbon": "provider_reported_when_available",
        },
        "versions": {
            "pricing": PRICING_VERSION,
            "energy": ENERGY_VERSION,
        },
    }

    canonical = _canonical_json(body)
    packet_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "packet_hash": packet_hash,
        "body": body,
        "canonical_json": canonical,
        "generated_at": _now_iso(),
    }


def store_packet(store: IndexStore, event_id: str) -> dict:
    """Build the packet and persist it. Returns the packet."""
    pkt = build_packet(store, event_id)
    store.upsert_evidence_packet({
        "event_id": event_id,
        "packet_hash": pkt["packet_hash"],
        "packet_json": pkt["canonical_json"],
        "pricing_version": PRICING_VERSION,
        "energy_version": ENERGY_VERSION,
        "generated_at": pkt["generated_at"],
    })
    return pkt


def verify_packet(packet_json: str, expected_hash: str) -> bool:
    """Re-derive the hash from a stored packet body and compare."""
    return hashlib.sha256(packet_json.encode("utf-8")).hexdigest() == expected_hash
