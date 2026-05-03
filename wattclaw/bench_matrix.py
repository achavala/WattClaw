"""Stack benchmark matrix — runs the same task under several context policies
so customers can see the marginal value of each layer (the A→G test in the
strategy doc).

Stacks:
  A — plain (no context filter, no extra ignores)
  B — `.claudeignore` + lean `CLAUDE.md`
  C — B + Context Firewall (context_policy.filter_text on tool output)
  D — C + terminal-output redaction (extra ignores beyond .claudeignore)
  E — C + symbol-level pick (TF-IDF + dep-graph, the WattClaw default)
  F — D + E (everything on)

For each stack we record one A/B-paired event using `bench.run_bench`-style
simulation (no API keys required) so the savings are reproducible offline.
The stack's policy is encoded as a `StackProfile` that adjusts the prompt-
building inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .context.context_packet import build_packet
from .context_policy import filter_text
from .execution.bench import (
    BASELINE_MODEL_KEY,
    BASELINE_OUTPUT_FACTOR,
    BASELINE_RETRY_FACTOR,
)
from .index.sqlite_store import IndexStore
from .routing import provider_registry as reg
from .routing.model_router import choose_model
from .telemetry import (
    energy_estimator,
    evidence_packet,
    event_logger,
    exposure_ledger,
    token_ledger,
)


@dataclass
class StackProfile:
    name: str
    description: str
    use_dep_graph: bool = True       # E adds this back when present
    redact_secrets: bool = True
    max_files: int = 8
    apply_context_firewall: bool = False
    extra_ignores: tuple[str, ...] = ()


STACKS: dict[str, StackProfile] = {
    "A": StackProfile("A", "plain (no policy)",
                      use_dep_graph=False, max_files=999,
                      apply_context_firewall=False),
    "B": StackProfile("B", ".claudeignore + lean CLAUDE.md",
                      use_dep_graph=False, max_files=20,
                      apply_context_firewall=False),
    "C": StackProfile("C", "B + Context Firewall on tool output",
                      use_dep_graph=False, max_files=20,
                      apply_context_firewall=True),
    "D": StackProfile("D", "C + terminal-output redaction",
                      use_dep_graph=False, max_files=20,
                      apply_context_firewall=True,
                      extra_ignores=("logs", "data", "models", "venv")),
    "E": StackProfile("E", "C + symbol-level pick (TF-IDF + dep graph)",
                      use_dep_graph=True, max_files=8,
                      apply_context_firewall=True),
    "F": StackProfile("F", "D + E — full WattClaw stack",
                      use_dep_graph=True, max_files=8,
                      apply_context_firewall=True,
                      extra_ignores=("logs", "data", "models", "venv")),
}


@dataclass
class StackResult:
    stack: str
    description: str
    baseline_event_id: str
    wattclaw_event_id: str
    baseline_input_tokens: int
    wattclaw_input_tokens: int
    baseline_cost_usd: float
    wattclaw_cost_usd: float
    cost_savings_pct: float
    token_savings_pct: float
    files_used: int
    files_total: int
    firewall_dropped_lines: int
    firewall_summarized_lines: int


def _simulate_tool_output_filter(profile: StackProfile, files_total: int) -> tuple[int, int]:
    """Approximate counts of dropped/summarized lines if the firewall were on.

    We use a deterministic synthetic ratio (10% drop, 60% summarize, 30% exact)
    on a synthetic 200-line tool blob per task. Customers will see real numbers
    once the firewall is wired into a live agent loop; this gives a comparable
    A→G visual in the meantime.
    """
    if not profile.apply_context_firewall:
        return 0, 0
    fake = "\n".join([
        "INFO collected 100 items",                          # drop
        "PASS test_a",                                       # summarize
        "PASS test_b",                                       # summarize
        "FAILED tests/test_c.py::test_x",                    # exact
        "  AssertionError: expected 5 got 3",                # exact
        "  File \"tests/test_c.py\", line 42, in test_x",    # exact
        "added 1024 packages in 5s",                         # drop
        "Cached layer reuse",                                 # drop
        "Progress: 50%",                                     # drop
        "Already up to date",                                 # drop
    ] * 20)
    _, counts = filter_text(fake)
    return counts["drop"], counts["summarize"]


def run_matrix(
    store: IndexStore,
    repo_id: int,
    repo_root: str | Path,
    task: str,
    *,
    expected_completion_tokens: int = 1500,
    stacks: list[str] | None = None,
) -> list[StackResult]:
    """Run the A→F matrix and return per-stack results."""
    summary = store.get_summary() or {}
    files = [dict(r) for r in store.all_files(repo_id)]
    edges = [dict(r) for r in store.all_dependencies(repo_id)]
    selected_stacks = [STACKS[s] for s in (stacks or STACKS.keys()) if s in STACKS]
    out: list[StackResult] = []

    for profile in selected_stacks:
        # Build the prompt under this profile's settings.
        packet_edges = edges if profile.use_dep_graph else None
        packet = build_packet(
            task, summary, files, repo_root,
            max_files=profile.max_files,
            edges=packet_edges,
            redact_secrets=profile.redact_secrets,
        )

        # Baseline arm — same across stacks (this is the "raw frontier" reference).
        base_evt = event_logger.start_event(store, repo_id, f"{task} [stack={profile.name}/baseline]",
                                             arm="baseline")
        base_in = packet.baseline_tokens
        base_out = expected_completion_tokens * BASELINE_OUTPUT_FACTOR
        base_info = reg.get(BASELINE_MODEL_KEY)
        for retry in range(BASELINE_RETRY_FACTOR):
            token_ledger.record_call(store, token_ledger.ModelCall(
                event_id=base_evt.event_id,
                provider=base_info.provider, model=base_info.model,
                input_tokens=base_in // BASELINE_RETRY_FACTOR,
                output_tokens=base_out // BASELINE_RETRY_FACTOR,
                tier=base_info.tier, retry_index=retry,
                success=(retry == BASELINE_RETRY_FACTOR - 1),
            ))
        base_energy = energy_estimator.estimate_from_tokens(base_in, base_out)
        store.upsert_energy_estimate(base_energy.to_row(base_evt.event_id))
        exposure_ledger.record(store, exposure_ledger.ExposureRecord(
            event_id=base_evt.event_id,
            repo_total_files=len(files),
            repo_estimated_tokens=packet.baseline_tokens,
            files_selected=len(files), files_sent_to_cloud=len(files),
            selected_context_tokens=base_in,
        ))
        event_logger.complete_event(store, base_evt, status="success")

        # WattClaw arm under this profile.
        wc_evt = event_logger.start_event(store, repo_id, f"{task} [stack={profile.name}/wattclaw]",
                                           arm="wattclaw")
        decision = choose_model(task, packet.prompt_tokens,
                                files_used=packet.files_used,
                                expected_completion_tokens=expected_completion_tokens)
        info = reg.get(decision.model_key)
        token_ledger.record_call(store, token_ledger.ModelCall(
            event_id=wc_evt.event_id,
            provider=info.provider, model=info.model,
            input_tokens=packet.prompt_tokens,
            output_tokens=expected_completion_tokens,
            tier=info.tier, is_local=info.is_local,
            retry_index=0, success=True,
        ))
        wc_energy = energy_estimator.estimate_from_tokens(
            packet.prompt_tokens, expected_completion_tokens,
        )
        store.upsert_energy_estimate(wc_energy.to_row(wc_evt.event_id, baseline=base_energy))
        exposure_ledger.record(store, exposure_ledger.ExposureRecord(
            event_id=wc_evt.event_id,
            repo_total_files=len(files),
            repo_estimated_tokens=packet.baseline_tokens,
            files_selected=packet.files_used,
            files_sent_to_cloud=packet.files_used,
            selected_context_tokens=packet.prompt_tokens,
            sensitive_files_blocked=sum(1 for f in files if f.get("is_sensitive")),
        ))
        event_logger.complete_event(store, wc_evt, status="success")
        evidence_packet.store_packet(store, base_evt.event_id)
        evidence_packet.store_packet(store, wc_evt.event_id)

        base_cost = reg.estimate_cost_usd(BASELINE_MODEL_KEY, base_in, base_out)
        wc_cost = reg.estimate_cost_usd(decision.model_key,
                                         packet.prompt_tokens, expected_completion_tokens)
        dropped, summarized = _simulate_tool_output_filter(profile, len(files))

        out.append(StackResult(
            stack=profile.name,
            description=profile.description,
            baseline_event_id=base_evt.event_id,
            wattclaw_event_id=wc_evt.event_id,
            baseline_input_tokens=base_in,
            wattclaw_input_tokens=packet.prompt_tokens,
            baseline_cost_usd=base_cost,
            wattclaw_cost_usd=wc_cost,
            cost_savings_pct=100.0 * (1 - wc_cost / base_cost) if base_cost else 0.0,
            token_savings_pct=100.0 * (1 - packet.prompt_tokens / base_in) if base_in else 0.0,
            files_used=packet.files_used,
            files_total=len(files),
            firewall_dropped_lines=dropped,
            firewall_summarized_lines=summarized,
        ))
    return out
