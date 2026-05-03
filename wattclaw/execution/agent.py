"""End-to-end coding agent: build packet → call provider → apply diff → run tests.

Orchestrates the local→cloud retry loop:
  1. Try the model the router picked.
  2. Apply diff in worktree.
  3. Run tests + lint.
  4. If anything fails and we haven't exhausted the escalation ladder,
     escalate to the next tier and retry.
Every attempt is recorded as a `model_call` for the same event so the evidence
packet captures the full retry history.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from ..context.context_packet import ContextPacket
from ..index.sqlite_store import IndexStore
from ..providers import anthropic_provider, local_ollama, openai_provider
from ..routing import provider_registry as reg
from ..telemetry.event_logger import Event
from ..telemetry.token_ledger import ModelCall, record_call
from .diff_extractor import extract_diff
from .patch_applier import PatchResult, apply_unified_diff
from .test_runner import CommandResult, run_command
from .worktree_manager import Worktree


# Escalation ladder: if a tier fails its tests, jump to the next.
ESCALATION = ["local", "cheap", "mid", "frontier"]


@dataclass
class AttemptResult:
    model_key: str
    diff_applied: bool
    tests_passed: bool
    test_results: list[CommandResult]
    response_text: str
    cost_usd: float
    elapsed_ms: int
    cached_input_tokens: int = 0


def _build_prompt(packet: ContextPacket, hint: str | None = None) -> str:
    base = packet.render_prompt()
    instr = (
        "\n# Output format\n"
        "Return ONLY a unified diff inside a ```diff fenced block. "
        "Do not include any other commentary. The diff must apply cleanly with "
        "`git apply` from the repo root. Use `diff --git a/<path> b/<path>` headers."
    )
    if hint:
        instr += f"\n# Previous attempt failed\n{hint}\n"
    return base + instr


def _call_provider(
    model_key: str, prompt: str,
    *,
    on_chunk=None,
) -> tuple[str, int, int, int, int]:
    """Returns (text, input_tokens, output_tokens, cached_input_tokens, latency_ms)."""
    info = reg.get(model_key)
    t0 = time.monotonic()
    if info.is_local:
        if not local_ollama.is_available():
            raise RuntimeError("Ollama not available; install/start it or pick a cloud model.")
        c = local_ollama.complete(prompt, model=info.model, on_chunk=on_chunk)
    elif info.provider == "anthropic":
        if not anthropic_provider.is_available():
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        c = anthropic_provider.complete(prompt, model=info.model, on_chunk=on_chunk)
    elif info.provider == "openai":
        if not openai_provider.is_available():
            raise RuntimeError("OPENAI_API_KEY not set")
        c = openai_provider.complete(prompt, model=info.model, on_chunk=on_chunk)
    else:
        raise RuntimeError(f"Unknown provider: {info.provider}")
    return (
        c.text, c.prompt_tokens, c.completion_tokens,
        getattr(c, "cached_input_tokens", 0),
        int((time.monotonic() - t0) * 1000),
    )


def _run_tests(worktree: Worktree, test_commands: list[str]) -> list[CommandResult]:
    results: list[CommandResult] = []
    for cmd in test_commands:
        try:
            results.append(run_command(cmd, cwd=worktree.path, timeout=300.0))
        except Exception as exc:  # noqa: BLE001  surface in result, don't crash the agent
            results.append(CommandResult(
                command=cmd, returncode=-1, stdout="", stderr=str(exc),
            ))
    return results


def attempt(
    store: IndexStore,
    event: Event,
    packet: ContextPacket,
    worktree: Worktree,
    test_commands: list[str],
    *,
    model_key: str,
    retry_index: int,
    hint: str | None = None,
    on_chunk=None,
) -> AttemptResult:
    info = reg.get(model_key)
    prompt = _build_prompt(packet, hint=hint)
    text, inp, outp, cached, latency = _call_provider(
        model_key, prompt, on_chunk=on_chunk,
    )

    diff = extract_diff(text)
    diff_applied = False
    if diff:
        pr: PatchResult = apply_unified_diff(diff, worktree.path)
        diff_applied = pr.applied

    tests = _run_tests(worktree, test_commands) if diff_applied else []
    tests_passed = bool(tests) and all(t.success for t in tests)

    # Provider returned `inp` as fresh+cached; split for accurate billing.
    fresh_input = max(0, inp - cached)
    call = ModelCall(
        event_id=event.event_id,
        provider=info.provider,
        model=info.model,
        input_tokens=fresh_input,
        cached_input_tokens=cached,
        output_tokens=outp,
        latency_ms=latency,
        retry_index=retry_index,
        success=tests_passed,
        prompt=prompt,
        response=text,
        is_local=info.is_local,
        tier=info.tier,
    )
    record_call(store, call)
    return AttemptResult(
        model_key=model_key,
        diff_applied=diff_applied,
        tests_passed=tests_passed,
        test_results=tests,
        response_text=text,
        cost_usd=call.cost_usd,
        elapsed_ms=latency,
        cached_input_tokens=cached,
    )


def _next_tier(current: str) -> str | None:
    try:
        i = ESCALATION.index(current)
    except ValueError:
        return None
    return ESCALATION[i + 1] if i + 1 < len(ESCALATION) else None


def _candidate_for_tier(tier: str) -> str | None:
    candidates = reg.models_by_tier(tier)
    return candidates[0] if candidates else None


def run_with_escalation(
    store: IndexStore,
    event: Event,
    packet: ContextPacket,
    worktree: Worktree,
    test_commands: list[str],
    *,
    starting_model_key: str,
    max_attempts: int = 3,
    on_chunk=None,
) -> list[AttemptResult]:
    attempts: list[AttemptResult] = []
    current_key = starting_model_key
    hint: str | None = None
    for i in range(max_attempts):
        res = attempt(
            store, event, packet, worktree, test_commands,
            model_key=current_key, retry_index=i, hint=hint, on_chunk=on_chunk,
        )
        attempts.append(res)
        if res.tests_passed:
            return attempts
        # Build a hint for the next attempt: failing test output (truncated).
        if res.test_results:
            tail = "\n".join(
                (t.stdout[-1000:] + "\n" + t.stderr[-1000:]).strip()
                for t in res.test_results if not t.success
            )
            hint = f"Tests failed. Recent output:\n{tail}"
        elif not res.diff_applied:
            hint = "The diff did not apply. Make sure to use `diff --git a/<path> b/<path>` headers and exact line numbers."

        # Escalate one tier.
        info = reg.get(current_key)
        nxt_tier = _next_tier(info.tier)
        if nxt_tier is None:
            break
        nxt = _candidate_for_tier(nxt_tier)
        if nxt is None:
            break
        current_key = nxt
    return attempts
