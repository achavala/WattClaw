"""Import Cursor / Claude Code / Codex session data into WattClaw's evidence store.

Three input shapes are supported (all best-effort — formats change):

  1. Cursor billing CSV exported from cursor.com/settings (date,model,cost,tokens)
  2. Claude Code session JSONL  (~/.claude/sessions/*.jsonl style)
  3. Generic JSONL with at minimum {ts, model, input_tokens, output_tokens, cost_usd}

The importer normalizes each row into a SessionRow and writes it to the
existing `model_calls` table under a synthetic `events` row per file.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ..index.sqlite_store import IndexStore
from ..routing import provider_registry as reg
from ..telemetry.event_logger import Event, complete_event, start_event
from ..telemetry.token_ledger import ModelCall, record_call


# --- Cursor model name → registry key best-effort mapping. Customers can
# extend via .wattclaw/pricing.toml since unknown models bill at $0.
_CURSOR_TO_REGISTRY = {
    "claude-3.5-sonnet": "anthropic/claude-sonnet-4-6",
    "claude-3.7-sonnet": "anthropic/claude-sonnet-4-6",
    "claude-sonnet-4.6": "anthropic/claude-sonnet-4-6",
    "claude-sonnet-4-6": "anthropic/claude-sonnet-4-6",
    "claude-opus-4.7":   "anthropic/claude-opus-4-7",
    "claude-opus-4-7":   "anthropic/claude-opus-4-7",
    "claude-haiku-4.5":  "anthropic/claude-haiku-4-5",
    "claude-haiku-4-5":  "anthropic/claude-haiku-4-5",
    "gpt-5.5":           "openai/gpt-5.5",
    "gpt-5":             "openai/gpt-5.5",
    "auto":              "anthropic/claude-haiku-4-5",
    "composer":          "anthropic/claude-haiku-4-5",
}


@dataclass
class SessionRow:
    ts: str
    model: str                      # raw, as reported by provider
    provider: str                   # 'anthropic' | 'openai' | 'cursor' | 'unknown'
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None   # explicit cost when the source reports it
    task: str = ""

    def registry_key(self) -> str | None:
        """Best-effort map to a known WattClaw model key."""
        norm = self.model.lower().strip()
        if norm in _CURSOR_TO_REGISTRY:
            return _CURSOR_TO_REGISTRY[norm]
        # Substring fallback: opus/sonnet/haiku/gpt
        for key, val in _CURSOR_TO_REGISTRY.items():
            if key in norm:
                return val
        return None


@dataclass
class ImportResult:
    rows: int = 0
    cost_total: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    event_id: str | None = None
    source: str = ""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_cursor_csv(text: str) -> list[SessionRow]:
    """Cursor billing CSV. Headers we look for: date/timestamp, model, cost, tokens."""
    rows: list[SessionRow] = []
    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        return rows
    headers = {h.lower().strip(): h for h in reader.fieldnames}

    def get(row, *names) -> str:
        for n in names:
            if n in headers:
                return (row.get(headers[n]) or "").strip()
        return ""

    for row in reader:
        ts = get(row, "date", "timestamp", "time", "created_at") or _now_iso()
        model = get(row, "model", "model_name", "engine") or "unknown"
        cost = get(row, "cost", "cost_usd", "amount", "total")
        tokens = get(row, "tokens", "total_tokens")
        in_tok = get(row, "input_tokens", "prompt_tokens")
        out_tok = get(row, "output_tokens", "completion_tokens")

        try:
            cost_v = float(cost.lstrip("$").replace(",", "")) if cost else None
        except ValueError:
            cost_v = None

        if not in_tok and tokens:
            # Cursor often reports a single combined token count; assume
            # 80/20 input/output split (typical coding-agent ratio).
            try:
                t = int(float(tokens))
                in_tok = str(int(t * 0.8))
                out_tok = str(int(t * 0.2))
            except ValueError:
                in_tok = "0"; out_tok = "0"

        rows.append(SessionRow(
            ts=ts,
            model=model,
            provider="cursor",
            input_tokens=int(float(in_tok or 0)),
            output_tokens=int(float(out_tok or 0)),
            cost_usd=cost_v,
            task=get(row, "task", "description"),
        ))
    return rows


def parse_claude_jsonl(text: str) -> list[SessionRow]:
    """Claude Code-style JSONL — one event per line.

    Tolerant of minor schema variation: looks for any of `usage.input_tokens`,
    `tokens.in`, `prompt_tokens` etc.
    """
    out: list[SessionRow] = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            evt = json.loads(raw)
        except json.JSONDecodeError:
            continue
        usage = evt.get("usage") or evt.get("tokens") or {}
        model = evt.get("model") or evt.get("model_name") or "unknown"
        in_tok = (usage.get("input_tokens")
                  or usage.get("prompt_tokens")
                  or usage.get("in") or 0)
        out_tok = (usage.get("output_tokens")
                   or usage.get("completion_tokens")
                   or usage.get("out") or 0)
        cached = (usage.get("cache_read_input_tokens")
                  or usage.get("cached_input_tokens") or 0)
        ts = evt.get("ts") or evt.get("timestamp") or _now_iso()
        out.append(SessionRow(
            ts=str(ts),
            model=str(model),
            provider="anthropic" if "claude" in str(model).lower() else "unknown",
            input_tokens=int(in_tok),
            cached_input_tokens=int(cached),
            output_tokens=int(out_tok),
            cost_usd=evt.get("cost_usd"),
            task=evt.get("task", ""),
        ))
    return out


def import_file(store: IndexStore, repo_id: int, path: str | Path) -> ImportResult:
    """Detect format from extension + content sniff, import as one event."""
    p = Path(path)
    text = p.read_text(errors="ignore")
    if p.suffix.lower() == ".csv":
        rows = parse_cursor_csv(text)
        source = "cursor-csv"
    elif p.suffix.lower() in (".jsonl", ".ndjson"):
        rows = parse_claude_jsonl(text)
        source = "claude-jsonl"
    else:
        # Try CSV first, then JSONL.
        rows = parse_cursor_csv(text) or parse_claude_jsonl(text)
        source = "auto"

    if not rows:
        return ImportResult(source=source)

    # One synthetic event per imported file so cost_calculator/savings_report
    # can aggregate by file.
    evt = start_event(store, repo_id, f"imported:{p.name}", arm="baseline")
    cost_total = 0.0
    by_model: dict[str, float] = {}
    for r in rows:
        info_key = r.registry_key()
        info = reg.get(info_key) if info_key else None
        # If the source reported an explicit cost, honor it; otherwise compute.
        if r.cost_usd is not None:
            cost = r.cost_usd
        elif info_key:
            cost = reg.estimate_cost_usd(
                info_key, r.input_tokens, r.output_tokens,
                cached_input_tokens=r.cached_input_tokens,
            )
        else:
            cost = 0.0
        record_call(store, ModelCall(
            event_id=evt.event_id,
            provider=info.provider if info else r.provider,
            model=info.model if info else r.model,
            input_tokens=r.input_tokens,
            cached_input_tokens=r.cached_input_tokens,
            output_tokens=r.output_tokens,
            tier=info.tier if info else "unknown",
            is_local=bool(info and info.is_local),
            success=True,
            ts=r.ts,
            # Honor source-of-truth cost from the billing CSV when present;
            # otherwise let the property compute from registry pricing.
            explicit_cost_usd=r.cost_usd,
        ))
        cost_total += cost
        key = info_key or r.model
        by_model[key] = by_model.get(key, 0.0) + cost
    complete_event(store, evt, status="success")

    return ImportResult(
        rows=len(rows),
        cost_total=cost_total,
        by_model=by_model,
        event_id=evt.event_id,
        source=source,
    )
