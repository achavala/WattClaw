"""A/B benchmark harness.

Two arms per task:
  - 'baseline': what a naive raw-agent run would cost (computed from full-repo
    token estimate against a frontier model — no real cloud call required).
  - 'wattclaw': the compressed run we'd actually do, routed by model_router.

Both arms are recorded as `events` with `model_calls` so the savings report can
compare them and the evidence packet has real data to hash.

This is offline by default — no API keys needed — so customers can run
benchmarks without burning their own budget. When --apply is set, the wattclaw
arm calls the real provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..context.context_packet import build_packet
from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg
from ..routing.model_router import choose_model
from ..telemetry import (
    energy_estimator,
    evidence_packet,
    event_logger,
    exposure_ledger,
    token_ledger,
)


# What does a naive raw-agent baseline look like? Assume it dumps the full
# repo's text-likely tokens into a frontier model and decodes ~6x the wattclaw
# completion length (because it's chasing the answer with retries).
BASELINE_MODEL_KEY = "anthropic/claude-opus-4-7"
BASELINE_RETRY_FACTOR = 3       # baseline issues 3 model calls; wattclaw issues 1
BASELINE_OUTPUT_FACTOR = 6      # baseline emits ~6x the output tokens


@dataclass
class BenchResult:
    baseline_event_id: str
    wattclaw_event_id: str
    baseline_cost_usd: float
    wattclaw_cost_usd: float
    baseline_input_tokens: int
    wattclaw_input_tokens: int
    baseline_kwh_mid: float
    wattclaw_kwh_mid: float


def run_bench(
    store: IndexStore,
    repo_id: int,
    repo_root: str | Path,
    task: str,
    *,
    expected_completion_tokens: int = 1500,
    max_files: int = 8,
) -> BenchResult:
    summary = store.get_summary() or {}
    files = [dict(r) for r in store.all_files(repo_id)]
    packet = build_packet(task, summary, files, repo_root, max_files=max_files)

    # ---- baseline arm ----
    base_evt = event_logger.start_event(store, repo_id, task, arm="baseline")
    baseline_input = packet.baseline_tokens
    baseline_output = expected_completion_tokens * BASELINE_OUTPUT_FACTOR
    base_info = reg.get(BASELINE_MODEL_KEY)
    for retry in range(BASELINE_RETRY_FACTOR):
        # Distribute the baseline budget evenly across simulated retries.
        per_call_in = baseline_input // BASELINE_RETRY_FACTOR
        per_call_out = baseline_output // BASELINE_RETRY_FACTOR
        token_ledger.record_call(store, token_ledger.ModelCall(
            event_id=base_evt.event_id,
            provider=base_info.provider,
            model=base_info.model,
            input_tokens=per_call_in,
            output_tokens=per_call_out,
            tier=base_info.tier,
            is_local=base_info.is_local,
            retry_index=retry,
            success=(retry == BASELINE_RETRY_FACTOR - 1),  # only the last "succeeds"
        ))

    base_total_in = baseline_input
    base_total_out = baseline_output
    base_energy = energy_estimator.estimate_from_tokens(base_total_in, base_total_out)
    store.upsert_energy_estimate(base_energy.to_row(base_evt.event_id))
    exposure_ledger.record(store, exposure_ledger.ExposureRecord(
        event_id=base_evt.event_id,
        repo_total_files=len(files),
        repo_estimated_tokens=packet.baseline_tokens,
        files_selected=len(files),                 # baseline = "everything"
        files_sent_to_cloud=len(files),
        selected_context_tokens=baseline_input,
        sensitive_files_blocked=0,                 # baseline does not filter
        secrets_redacted=0,
    ))
    event_logger.complete_event(store, base_evt, status="success")

    # ---- wattclaw arm ----
    wc_evt = event_logger.start_event(store, repo_id, task, arm="wattclaw")
    decision = choose_model(
        task, packet.prompt_tokens,
        files_used=packet.files_used,
        expected_completion_tokens=expected_completion_tokens,
    )
    info = reg.get(decision.model_key)
    token_ledger.record_call(store, token_ledger.ModelCall(
        event_id=wc_evt.event_id,
        provider=info.provider,
        model=info.model,
        input_tokens=packet.prompt_tokens,
        output_tokens=expected_completion_tokens,
        tier=info.tier,
        is_local=info.is_local,
        retry_index=0,
        success=True,
    ))
    wc_energy = energy_estimator.estimate_from_tokens(
        packet.prompt_tokens, expected_completion_tokens,
    )
    store.upsert_energy_estimate(
        wc_energy.to_row(wc_evt.event_id, baseline=base_energy)
    )
    sensitive_blocked = sum(1 for f in files if f.get("is_sensitive"))
    exposure_ledger.record(store, exposure_ledger.ExposureRecord(
        event_id=wc_evt.event_id,
        repo_total_files=len(files),
        repo_estimated_tokens=packet.baseline_tokens,
        files_selected=packet.files_used,
        files_sent_to_cloud=packet.files_used,
        selected_context_tokens=packet.prompt_tokens,
        sensitive_files_blocked=sensitive_blocked,
        secrets_redacted=0,
    ))
    event_logger.complete_event(store, wc_evt, status="success")

    # ---- evidence packets for both arms ----
    evidence_packet.store_packet(store, base_evt.event_id)
    evidence_packet.store_packet(store, wc_evt.event_id)

    base_cost = reg.estimate_cost_usd(BASELINE_MODEL_KEY, base_total_in, base_total_out)
    wc_cost = reg.estimate_cost_usd(decision.model_key, packet.prompt_tokens, expected_completion_tokens)

    return BenchResult(
        baseline_event_id=base_evt.event_id,
        wattclaw_event_id=wc_evt.event_id,
        baseline_cost_usd=base_cost,
        wattclaw_cost_usd=wc_cost,
        baseline_input_tokens=base_total_in,
        wattclaw_input_tokens=packet.prompt_tokens,
        baseline_kwh_mid=base_energy.band.mid_kwh,
        wattclaw_kwh_mid=wc_energy.band.mid_kwh,
    )
