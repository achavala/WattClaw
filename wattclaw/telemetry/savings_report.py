"""Build the executive savings dashboard with proof labels (measured/calculated/estimated)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..index.sqlite_store import IndexStore
from .cost_calculator import cost_for_event, token_totals_for_event


# Proof labels are critical: customers must see what is measured vs. estimated.
PROOF_LABELS = {
    "tokens": "measured",
    "model_calls": "measured",
    "cost": "calculated_from_provider_pricing",
    "tests": "measured",
    "exposure": "measured",
    "local_energy": "measured_or_estimated",
    "remote_energy": "estimated_with_confidence_band",
    "h100_seconds_avoided": "estimated_with_confidence_band",
    "carbon": "provider_reported_when_available",
}


@dataclass
class EventKPIs:
    event_id: str
    arm: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    model_calls: int
    frontier_calls: int
    local_calls: int
    cost_usd: float
    failed_cost_usd: float
    tests_passed: int
    tests_total: int
    files_changed: int
    cloud_exposure_pct: float
    energy_kwh_low: float
    energy_kwh_mid: float
    energy_kwh_high: float


def _kpis_for_event(store: IndexStore, event_id: str) -> EventKPIs:
    ev = store.get_event(event_id)
    if ev is None:
        raise KeyError(event_id)
    tokens = token_totals_for_event(store, event_id)
    cost = cost_for_event(store, event_id)
    calls = store.model_calls_for_event(event_id)
    frontier = sum(1 for c in calls if (c["tier"] or "") == "frontier")
    local = sum(1 for c in calls if int(c["is_local"] or 0))
    tests = store.test_runs_for_event(event_id)
    tests_passed = sum(int(t["passed"] or 0) for t in tests)
    tests_total = sum(int(t["passed"] or 0) + int(t["failed"] or 0) for t in tests)
    pkt = store.get_context_packet(event_id)
    cloud_exposure = float(pkt["cloud_exposure_pct"]) if pkt else 0.0
    energy = store.get_energy_estimate(event_id)
    qual = store.get_quality(event_id)
    files_changed = int(qual["files_changed"]) if qual else 0
    return EventKPIs(
        event_id=event_id,
        arm=ev["arm"],
        input_tokens=tokens["input_tokens"] + tokens["cached_input_tokens"],
        output_tokens=tokens["output_tokens"],
        total_tokens=tokens["total_tokens"],
        model_calls=cost.call_count,
        frontier_calls=frontier,
        local_calls=local,
        cost_usd=cost.total_cost_usd,
        failed_cost_usd=cost.failed_cost_usd,
        tests_passed=tests_passed,
        tests_total=tests_total,
        files_changed=files_changed,
        cloud_exposure_pct=cloud_exposure,
        energy_kwh_low=float(energy["actual_kwh_low"]) if energy else 0.0,
        energy_kwh_mid=float(energy["actual_kwh_mid"]) if energy else 0.0,
        energy_kwh_high=float(energy["actual_kwh_high"]) if energy else 0.0,
    )


def _pct_reduction(baseline: float, actual: float) -> float:
    if baseline == 0:
        return 0.0
    return max(0.0, 1.0 - actual / baseline) * 100.0


def compare_event_pair(
    store: IndexStore, baseline_event_id: str, wattclaw_event_id: str,
) -> dict[str, Any]:
    """Build the AI Coding Power Bill comparing one baseline event vs. one wattclaw event."""
    b = _kpis_for_event(store, baseline_event_id)
    w = _kpis_for_event(store, wattclaw_event_id)

    if b.arm != "baseline" or w.arm != "wattclaw":
        raise ValueError("expected baseline/wattclaw arms in that order")

    rows: list[dict[str, Any]] = [
        {"kpi": "Input tokens", "baseline": b.input_tokens, "wattclaw": w.input_tokens,
         "savings_pct": _pct_reduction(b.input_tokens, w.input_tokens),
         "proof": PROOF_LABELS["tokens"]},
        {"kpi": "Output tokens", "baseline": b.output_tokens, "wattclaw": w.output_tokens,
         "savings_pct": _pct_reduction(b.output_tokens, w.output_tokens),
         "proof": PROOF_LABELS["tokens"]},
        {"kpi": "Total model calls", "baseline": b.model_calls, "wattclaw": w.model_calls,
         "savings_pct": _pct_reduction(b.model_calls, w.model_calls),
         "proof": PROOF_LABELS["model_calls"]},
        {"kpi": "Frontier calls", "baseline": b.frontier_calls, "wattclaw": w.frontier_calls,
         "savings_pct": _pct_reduction(b.frontier_calls, w.frontier_calls),
         "proof": PROOF_LABELS["model_calls"]},
        {"kpi": "AI cost (USD)", "baseline": b.cost_usd, "wattclaw": w.cost_usd,
         "savings_pct": _pct_reduction(b.cost_usd, w.cost_usd),
         "proof": PROOF_LABELS["cost"]},
        {"kpi": "Failed-attempt spend (USD)", "baseline": b.failed_cost_usd,
         "wattclaw": w.failed_cost_usd,
         "savings_pct": _pct_reduction(b.failed_cost_usd, w.failed_cost_usd),
         "proof": PROOF_LABELS["cost"]},
        {"kpi": "Cloud repo exposure %", "baseline": b.cloud_exposure_pct,
         "wattclaw": w.cloud_exposure_pct,
         "savings_pct": _pct_reduction(b.cloud_exposure_pct, w.cloud_exposure_pct),
         "proof": PROOF_LABELS["exposure"]},
        {"kpi": "Estimated remote energy (kWh, mid)",
         "baseline": b.energy_kwh_mid, "wattclaw": w.energy_kwh_mid,
         "savings_pct": _pct_reduction(b.energy_kwh_mid, w.energy_kwh_mid),
         "proof": PROOF_LABELS["remote_energy"]},
    ]

    energy_band_pct = (
        _pct_reduction(b.energy_kwh_high, w.energy_kwh_high),  # conservative
        _pct_reduction(b.energy_kwh_low,  w.energy_kwh_low),   # optimistic
    )

    return {
        "baseline_event_id": baseline_event_id,
        "wattclaw_event_id": wattclaw_event_id,
        "rows": rows,
        "energy_band_pct": {"low": energy_band_pct[0], "high": energy_band_pct[1]},
        "tests": {
            "baseline_passed": b.tests_passed, "baseline_total": b.tests_total,
            "wattclaw_passed": w.tests_passed, "wattclaw_total": w.tests_total,
            "proof": PROOF_LABELS["tests"],
        },
        "proof_legend": PROOF_LABELS,
    }


# ---- aggregate (program-level) view across many events ----

@dataclass
class ProgramReport:
    events: int
    baseline_events: int
    wattclaw_events: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    total_failed_cost_usd: float
    frontier_calls: int
    local_calls: int
    cloud_calls: int
    avg_cloud_exposure_pct: float
    energy_kwh_mid_total: float

    @property
    def frontier_avoidance_rate(self) -> float:
        total = self.frontier_calls + self.local_calls + self.cloud_calls
        if total == 0:
            return 0.0
        return 1.0 - (self.frontier_calls / total)

    @property
    def local_resolution_rate(self) -> float:
        total = self.frontier_calls + self.local_calls + self.cloud_calls
        return (self.local_calls / total) if total else 0.0


@dataclass
class LegacyLedgerReport:
    """View over the legacy `ledger` table written by `wattclaw patch --dry-run`."""
    tasks: int
    prompt_tokens: int
    baseline_tokens: int
    cost_usd: float
    baseline_cost_usd: float
    files_used: int
    files_total: int
    success: int
    local_calls: int
    cloud_calls: int

    @property
    def tokens_saved(self) -> int:
        return max(0, self.baseline_tokens - self.prompt_tokens)

    @property
    def cost_saved(self) -> float:
        return max(0.0, self.baseline_cost_usd - self.cost_usd)

    @property
    def cloud_exposure_ratio(self) -> float:
        if self.files_total == 0:
            return 0.0
        return min(1.0, self.files_used / self.files_total)

    @property
    def local_share(self) -> float:
        total = self.local_calls + self.cloud_calls
        return self.local_calls / total if total else 0.0


def build_report(store: IndexStore, repo_id: int | None = None) -> LegacyLedgerReport:
    """Read the legacy ledger table (used by `wattclaw patch --dry-run`)."""
    rows = store.ledger_entries(repo_id)
    if not rows:
        return LegacyLedgerReport(0, 0, 0, 0.0, 0.0, 0, 0, 0, 0, 0)
    prompt = sum(int(r["prompt_tokens"] or 0) for r in rows)
    baseline = sum(int(r["baseline_tokens"] or 0) for r in rows)
    cost = sum(float(r["cost_usd"] or 0) for r in rows)
    baseline_cost = sum(float(r["baseline_cost_usd"] or 0) for r in rows)
    files_used = sum(int(r["files_used"] or 0) for r in rows)
    files_total = sum(int(r["files_total"] or 0) for r in rows)
    success = sum(int(r["success"] or 0) for r in rows)
    local = sum(1 for r in rows if (r["provider"] or "") == "local")
    cloud = len(rows) - local
    return LegacyLedgerReport(
        tasks=len(rows), prompt_tokens=prompt, baseline_tokens=baseline,
        cost_usd=cost, baseline_cost_usd=baseline_cost,
        files_used=files_used, files_total=files_total, success=success,
        local_calls=local, cloud_calls=cloud,
    )


def program_report(store: IndexStore, repo_id: int) -> ProgramReport:
    events = store.events_for_repo(repo_id)
    if not events:
        return ProgramReport(0, 0, 0, 0, 0, 0.0, 0.0, 0, 0, 0, 0.0, 0.0)

    baseline_n = sum(1 for e in events if e["arm"] == "baseline")
    wattclaw_n = sum(1 for e in events if e["arm"] == "wattclaw")

    inp = out = 0
    cost = failed_cost = 0.0
    frontier = local = cloud = 0
    exposures: list[float] = []
    energy_mid = 0.0

    for e in events:
        eid = e["event_id"]
        toks = token_totals_for_event(store, eid)
        inp += toks["input_tokens"] + toks["cached_input_tokens"]
        out += toks["output_tokens"]
        cb = cost_for_event(store, eid)
        cost += cb.total_cost_usd
        failed_cost += cb.failed_cost_usd
        for c in store.model_calls_for_event(eid):
            tier = c["tier"] or ""
            if int(c["is_local"] or 0):
                local += 1
            elif tier == "frontier":
                frontier += 1
            else:
                cloud += 1
        pkt = store.get_context_packet(eid)
        if pkt:
            exposures.append(float(pkt["cloud_exposure_pct"]))
        en = store.get_energy_estimate(eid)
        if en:
            energy_mid += float(en["actual_kwh_mid"])

    avg_exp = (sum(exposures) / len(exposures)) if exposures else 0.0

    return ProgramReport(
        events=len(events),
        baseline_events=baseline_n,
        wattclaw_events=wattclaw_n,
        total_input_tokens=inp,
        total_output_tokens=out,
        total_cost_usd=cost,
        total_failed_cost_usd=failed_cost,
        frontier_calls=frontier,
        local_calls=local,
        cloud_calls=cloud,
        avg_cloud_exposure_pct=avg_exp,
        energy_kwh_mid_total=energy_mid,
    )
